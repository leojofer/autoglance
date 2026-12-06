import { expect, test } from "bun:test";
import { parseTargetUrl } from "./target-url";

test.each([
  ["https://example.com", "https://example.com/"],
  ["example.com/pricing", "https://example.com/pricing"],
  ["http://shop.example.co.uk/p?id=1", "http://shop.example.co.uk/p?id=1"],
  ["  https://8.8.8.8/ ", "https://8.8.8.8/"],
])("accepts %p", (input, url) => {
  expect(parseTargetUrl(input)).toEqual({ ok: true, url });
});

test.each([
  "",
  "not a url",
  "ftp://example.com",
  "javascript:alert(1)",
  "https://user:pass@example.com",
  "http://localhost:3000",
  "http://app.localhost",
  "http://intranet",
  "http://127.0.0.1",
  "http://0x7f.1",
  "http://10.0.0.5",
  "http://172.16.3.4",
  "http://192.168.1.1",
  "http://169.254.169.254/latest/meta-data",
  "http://100.64.0.1",
  "http://0.0.0.0",
  "http://[::1]",
  "http://[fd00::1]",
  "http://[fe80::1]",
  "http://[::ffff:127.0.0.1]",
  "http://printer.local",
])("rejects %p", (input) => {
  expect(parseTargetUrl(input).ok).toBe(false);
});
