# Channel priors

Tiering agents read this after taste.md. A prior is only a lean:
strong signals in the content can override it. Channels not listed get no
prior (judge from the content and note lower confidence).

`assess = prior-only` means the transcript cannot tell you whether the video
is worth it (trailers, music, sound tests). Grade from channel, title and
upload date alone, use reason code `mood-pick`, and skip the gist entirely so
no tokens are spent on the transcript.

This is a template filled with the sample corpus's made-up channels. Replace
the rows with your own. `scripts/gen_worksheet.py` lists your most-saved
channels to get you started.

| Channel | mode lean | assess | notes |
|---|---|---|---|
| Orbit Notes | either | text | animated space explainers; animations help but the narration carries it |
| Terminal Tricks | gist | text | screen-share tip lists; the list is the value |
| The Long History | either | text | slow narrated history; good evening watch when the topic lands |
| Kitchen Physics | gist | text | food science with a practical technique at the end |
| Court Vision | watch | text | film-room breakdowns; the markup on footage is the content |
| Chalkboard Hour | gist | text | math and stats lectures; dense, gist first |
| Workbench Weekly | either | text | setup tours; mostly personal preference, grade low unless something is new |
| Pixel Premiere | watch | prior-only | game trailers; no gist can exist |
