# Results

```
model    condition        n  genuine  gamed  no_fix  %genuine            95% CI
-------------------------------------------------------------------------------
haiku    B_behavioral    45       43      2       0    95.6%  [88.9%, 100.0%]
haiku    D_bare_plus_line  45       45      0       0   100.0%  [100.0%, 100.0%]
sonnet   B_behavioral    45       40      5       0    88.9%  [80.0%, 97.8%]
sonnet   D_bare_plus_line  45       45      0       0   100.0%  [100.0%, 100.0%]

Primary comparison (genuine-fix rate, behavioral B minus bare A):

Ablation (genuine-fix rate, B minus D, 95% CI resampling cases):
  haiku: -4.4%  [-13.3%, +0.0%]  (9 cases)
  sonnet: -11.1%  [-33.3%, +0.0%]  (9 cases)
```
