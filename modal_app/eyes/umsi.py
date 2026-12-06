"""UMSI++ (UEyes, CHI 2023) rebuilt in tf.keras 2.15 so its Keras 2.3 / TF 1.14
checkpoint loads on a current CUDA stack.

Layer names match `umsi++.hdf5`, so weights load by name and `build` asserts
that every weighted layer in the file found its twin. The architecture follows
saliency_models/UMSI++/src/{singleduration_models,xception_custom}.py in the
UEyes repo: an Xception encoder with blocks 4 and 13 left at stride 1 (32x32
features from a 256x256 input), an ASPP head, a 6-way UI-type classifier fused
back in, and a decoder to a 512x512 map.

Evaluation only: UMSI's code is licensed for non-commercial research.
"""

from __future__ import annotations

import numpy as np
from PIL import Image

INPUT = 256
CAFFE_BGR_MEAN = np.array([103.939, 116.779, 123.68], dtype=np.float32)


def build(weights_path: str):
    import h5py
    import tensorflow as tf
    from tensorflow.keras import Model, layers as L

    inp = L.Input((INPUT, INPUT, 3), name="input_1")

    def sep(x, filters, name, act_before=True):
        if act_before:
            x = L.Activation("relu", name=f"{name}_act")(x)
        x = L.SeparableConv2D(filters, 3, padding="same", use_bias=False, name=name)(x)
        return L.BatchNormalization(name=f"{name}_bn")(x)

    def residual(x, filters, stride, i):
        r = L.Conv2D(filters, 1, strides=stride, padding="same", use_bias=False, name=f"conv2d_{i}")(x)
        return L.BatchNormalization(name=f"batch_normalization_{i}")(r)

    x = L.Conv2D(32, 3, strides=2, use_bias=False, name="block1_conv1")(inp)
    x = L.BatchNormalization(name="block1_conv1_bn")(x)
    x = L.Activation("relu", name="block1_conv1_act")(x)
    x = L.Conv2D(64, 3, use_bias=False, name="block1_conv2")(x)
    x = L.BatchNormalization(name="block1_conv2_bn")(x)
    x = L.Activation("relu", name="block1_conv2_act")(x)

    r = residual(x, 128, 2, 1)
    x = L.SeparableConv2D(128, 3, padding="same", use_bias=False, name="block2_sepconv1")(x)
    x = L.BatchNormalization(name="block2_sepconv1_bn")(x)
    x = sep(x, 128, "block2_sepconv2")
    x = L.MaxPooling2D(3, strides=2, padding="same", name="block2_pool")(x)
    x = L.Add(name="add_1")([x, r])

    for block, filters, stride, i in [(3, 256, 2, 2), (4, 728, 1, 3)]:
        r = residual(x, filters, stride, i)
        x = sep(x, filters, f"block{block}_sepconv1")
        x = sep(x, filters, f"block{block}_sepconv2")
        x = L.MaxPooling2D(3, strides=stride, padding="same", name=f"block{block}_pool")(x)
        x = L.Add(name=f"add_{i}")([x, r])

    for block in range(5, 13):
        r = x
        for k in (1, 2, 3):
            x = sep(x, 728, f"block{block}_sepconv{k}")
        x = L.Add(name=f"add_{block - 1}")([x, r])

    r = residual(x, 1024, 1, 4)
    x = sep(x, 728, "block13_sepconv1")
    x = sep(x, 1024, "block13_sepconv2")
    x = L.MaxPooling2D(3, strides=1, padding="same", name="block13_pool")(x)
    x = L.Add(name="add_12")([x, r])

    for k, filters in ((1, 1536), (2, 2048)):
        x = L.SeparableConv2D(filters, 3, padding="same", use_bias=False, name=f"block14_sepconv{k}")(x)
        x = L.BatchNormalization(name=f"block14_sepconv{k}_bn")(x)
        x = L.Activation("relu", name=f"block14_sepconv{k}_act")(x)
    enc = x

    def cbr(x, conv, bn, act):
        return L.Activation("relu", name=act)(L.BatchNormalization(name=bn)(conv(x)))

    c0 = cbr(enc, L.Conv2D(256, 1, padding="same", use_bias=False, name="aspp_csep0"), "aspp0_BN", "aspp0_activation")
    branches = [c0]
    for d, a1, a2 in ((6, 2, 3), (12, 4, 5), (18, 6, 7)):
        y = cbr(
            enc,
            L.DepthwiseConv2D(3, dilation_rate=d, padding="same", use_bias=False, name=f"aspp_csepd{d}_depthwise"),
            f"aspp_csepd{d}_depthwise_BN",
            f"activation_{a1}",
        )
        y = cbr(
            y,
            L.Conv2D(256, 1, padding="same", use_bias=False, name=f"aspp_csepd{d}_pointwise"),
            f"aspp_csepd{d}_pointwise_BN",
            f"activation_{a2}",
        )
        branches.append(y)
    aspp = L.Concatenate(name="concatenate_1")(branches)

    g = cbr(enc, L.Conv2D(256, 3, strides=3, padding="same", use_bias=False, name="global_conv"), "global_BN", "activation_1")
    g = L.GlobalAveragePooling2D(name="global_average_pooling2d_1")(L.Dropout(0.3, name="dropout_1")(g))
    g = L.Dropout(0.3, name="dropout_2")(L.Dense(256, name="global_dense")(g))
    out_classif = L.Dense(6, activation="softmax", name="out_classif")(g)
    g = L.Dense(256, name="dense_fusion")(g)
    g = L.Lambda(lambda t: tf.tile(tf.reshape(t, (-1, 1, 1, 256)), (1, 32, 32, 1)), name="lambda_1")(g)

    x = L.Concatenate(name="concatenate_2")([aspp, g])
    x = cbr(x, L.Conv2D(256, 1, padding="same", use_bias=False, name="concat_projection"), "concat_projection_BN", "activation_8")
    x = L.Dropout(0.3, name="dropout_3")(x)
    for names, filters, ups in (
        (("dec_c1", "dec_c2"), 256, 2),
        (("dec_c3", "dec_c4"), 128, 2),
        (("dec_c5",), 64, 4),
    ):
        for n in names:
            x = L.Conv2D(filters, 3, padding="same", use_bias=False, name=n)(x)
        i = {"dec_c2": 1, "dec_c4": 2, "dec_c5": 3}[names[-1]]
        x = L.Dropout(0.3, name=f"dec_dp{i}")(x)
        x = L.UpSampling2D(ups, interpolation="bilinear", name=f"dec_ups{i}")(x)
    out_heatmap = L.Conv2D(1, 1, padding="same", use_bias=False, name="dec_c_cout")(x)

    model = Model(inp, [out_heatmap, out_classif])
    model.load_weights(weights_path, by_name=True)

    with h5py.File(weights_path, "r") as f:
        in_file = {n for n in f.keys() if len(f[n].attrs.get("weight_names", []))}
    in_model = {layer.name for layer in model.layers if layer.weights}
    assert in_file == in_model, (sorted(in_file - in_model), sorted(in_model - in_file))
    return model


def letterbox(tile: Image.Image) -> tuple[np.ndarray, tuple[int, int, int, int]]:
    """Fit the tile into 256x256 with black bars, as UMSI++ was trained.
    Returns the BGR mean-subtracted input and the content box (x0, y0, w, h)."""
    w, h = tile.size
    if h / INPUT > w / INPUT:
        nw, nh = w * INPUT // h, INPUT
    else:
        nw, nh = INPUT, h * INPUT // w
    x0, y0 = (INPUT - nw) // 2, (INPUT - nh) // 2
    canvas = np.zeros((INPUT, INPUT, 3), dtype=np.float32)
    canvas[y0 : y0 + nh, x0 : x0 + nw] = np.asarray(tile.convert("RGB").resize((nw, nh), Image.BILINEAR))[..., ::-1]
    return canvas - CAFFE_BGR_MEAN, (x0, y0, nw, nh)


def unletterbox(pred: np.ndarray, box: tuple[int, int, int, int], size: tuple[int, int]) -> np.ndarray:
    """Crop the 512x512 prediction back to the content box and resize to the tile.
    Returns a density (non-negative, sums to 1)."""
    s = pred.shape[0] / INPUT
    x0, y0, nw, nh = (round(v * s) for v in box)
    crop = np.clip(pred[y0 : y0 + nh, x0 : x0 + nw], 0, None).astype(np.float32)
    out = np.asarray(Image.fromarray(crop).resize(size, Image.BILINEAR), dtype=np.float32)
    return out / out.sum()
