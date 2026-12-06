# Sources a change can cite

Every change autoglance proposes cites one study from a fixed catalogue,
`modal_app/rewrite/sources.py`. The rewrite model picks a source by id and
never writes one, so it can't make up a paper. The validator rejects an op
that cites nothing, cites an id that isn't in the catalogue, or cites a study
that doesn't back that kind of change (for example Fitts' law for a text
rewrite).

Each source below was opened and read on 2026-12-06. The finding in the
catalogue repeats only what the source itself says, with its own numbers.

| Id | Source | Backs | How it was checked |
|---|---|---|---|
| `nng-scrolling-attention` | Fessenden, *Scrolling and Attention*, Nielsen Norman Group, 2018 | move, clone, insert | Read the article: 57% of viewing time above the fold, 74% in the first two screenfuls. |
| `nng-f-pattern` | Nielsen, *F-Shaped Pattern For Reading Web Content*, Nielsen Norman Group, 2006 | replace_text, move, insert | Read the article: users read the third word of a line much less often than the first two; state the most important information first. |
| `nng-how-users-read` | Nielsen, *How Users Read on the Web*, Nielsen Norman Group, 1997 | replace_text, remove | Read the article: 79% of test users scanned; concise text (about half the words) was 58% more usable. |
| `nng-layer-cake` | Pernice, *The Layer-Cake Pattern of Scanning Content on the Web*, Nielsen Norman Group, 2019 | replace_text, restyle, insert | Read the article: the layer-cake pattern (fixating on headings that stand out and describe their section) is by far the most effective way to scan. |
| `nng-flat-ui` | Moran, *Flat UI Elements Attract Less Attention and Cause Uncertainty*, Nielsen Norman Group, 2017 | restyle | Read the article: weak signifiers meant 22% more time and 25% more fixations, both significant. |
| `nng-minimalist-design` | Fessenden, *Aesthetic and Minimalist Design (Usability Heuristic #8)*, Nielsen Norman Group, 2021 | remove, replace_text | Read the article: every extra unit of information competes with the relevant units and diminishes their visibility. |
| `nng-social-proof` | Cardello, *Social Proof in the User Experience*, Nielsen Norman Group, 2014 | insert, move, clone | Read the article: people reference others' behaviour to guide their own, even when they say they don't. |
| `spiegel-online-reviews` | Medill Spiegel Research Center, *How Online Reviews Influence Sales*, Northwestern University, 2017 | insert, move | Read the research page: purchase likelihood with five reviews is 270% greater than with none. |
| `nng-show-price` | Loranger, *State the Price to Give B2B Sites a Competitive Advantage*, Nielsen Norman Group, 2013 | move, insert, restyle | Read the article: in studies, participants went to competitors' sites when a site didn't show prices. |
| `lindgaard-2006` | Lindgaard, Fernandes, Dudek, Brown, *Attention web designers: You have 50 milliseconds to make a good first impression!*, Behaviour & Information Technology 25(2), 2006 | restyle | Metadata checked on Crossref (DOI 10.1080/01449290500330448); finding checked in Nature's news report of the study: 50 ms appeal ratings matched ratings after longer viewing. |
| `rello-2016` | Rello, Pielot, Marcos, *Make It Big! The Effect of Font Size and Line Spacing on Online Readability*, CHI 2016 | restyle | Metadata checked on Crossref (DOI 10.1145/2858036.2858204); finding checked in a summary quoting the paper: 104 participants with eyetracking, readability and comprehension improved up to 18 pt. |
| `fitts-1954` | Fitts, *The information capacity of the human motor system in controlling the amplitude of movement*, Journal of Experimental Psychology 47(6), 1954 | restyle, move, clone | Metadata checked on Crossref (DOI 10.1037/h0055392) and the paper's PDF: difficulty, and so movement time, rises with distance and falls with target width. |

## Adding a source

1. Read the source itself, not a summary of a summary.
2. Write its finding in one plain line, with its own numbers.
3. Pick only the op kinds it really supports.
4. Add it to `CATALOGUE` and a row here saying how you checked it.
