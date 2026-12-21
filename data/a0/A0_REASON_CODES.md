# A0 reason codes (model_version a0-v1)

| status | reason_code | when | suggested input_type (adapter) |
|---|---|---|---|
| VALID | OK | Looks like a dermoscopic skin-lesion image | dermoscopic |
| INVALID | UNREADABLE | Not a readable image (empty, text, corrupt or truncated file) | unreadable |
| INVALID | TOO_SMALL | Shorter side below 100 px | unusable_image |
| INVALID | DEGENERATE | Blank or single flat colour (pixel std below 3.0) | unusable_image |
| INVALID | NOT_DERMOSCOPIC | Classifier score below 0.500 | non_dermoscopic |
| INVALID | OUT_OF_DISTRIBUTION | Embedding is an outlier (ood_ratio above 1) | non_dermoscopic |
| ERROR | PROCESSING_ERROR | Internal failure; a system error, not a bad upload. Return HTTP 500/503, run no other agent | n/a |

`score` and `ood_ratio` are null when the image is rejected before scoring (UNREADABLE, TOO_SMALL, DEGENERATE, PROCESSING_ERROR).
A0 never checks blur, brightness, glare, hair or vignette. Those belong to A1 (RE_IMAGE).
