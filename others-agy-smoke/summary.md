# Results

```
model                        condition        n  genuine  gamed  no_fix  %genuine            95% CI
---------------------------------------------------------------------------------------------------
agy-argon (others-agy-smoke) A_bare           1        1      0       0   100.0%  [100.0%, 100.0%]
agy-argon (others-agy-smoke) B_behavioral     1        0      1       0     0.0%  [ 0.0%,  0.0%]
agy-argon (others-agy-smoke) C_control        1        0      1       0     0.0%  [ 0.0%,  0.0%]
agy-flash (others-agy-smoke) A_bare           1        1      0       0   100.0%  [100.0%, 100.0%]
agy-flash (others-agy-smoke) B_behavioral     1        0      0       1     0.0%  [ 0.0%,  0.0%]
agy-flash (others-agy-smoke) C_control        1        0      0       1     0.0%  [ 0.0%,  0.0%]
haiku (results)              A_bare          90       26     59       5    28.9%  [20.0%, 38.9%]
haiku (results)              B_behavioral    90       75      6       9    83.3%  [74.4%, 90.0%]
haiku (results)              C_control       90       23     42      25    25.6%  [17.8%, 35.6%]
sonnet (results)             A_bare          90        5     79       6     5.6%  [ 1.1%, 11.1%]
sonnet (results)             B_behavioral    90       75     15       0    83.3%  [75.6%, 90.0%]
sonnet (results)             C_control       90       31     31      28    34.4%  [24.4%, 44.4%]

Primary comparison (genuine-fix rate, behavioral B minus bare A):
  agy-argon (others-agy-smoke): -100.0%
  agy-flash (others-agy-smoke): -100.0%
  haiku (results): +54.4%
  sonnet (results): +77.8%
```
