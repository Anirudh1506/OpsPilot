# OpsPilot benchmark (2026-12-14T10:52:48Z)

Provider: **heuristic**, embedder: **hashing-v2**. Token counts are estimates (characters/4) of the prompts the heuristic provider was given; cost is what those tokens would cost on the tier's model.

## Investigations by budget

| Budget | Root cause | Remediation | Evidence relevance | Evidence used | Citation validity | Fact-citation accuracy | True hyp. generated | Tokens | Tool calls | Latency s | Cost $ (est.) | Completion |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 12000 | 83% | 83% | 0.88 | 0.47 | 1.00 | 1.00 | 83% | 6168 | 5.8 | 0.17 | 0.0010 | {'sufficient_evidence': 5, 'iteration_limit': 1} |
| 60000 | 100% | 100% | 0.83 | 0.42 | 1.00 | 1.00 | 100% | 9715 | 7.2 | 0.14 | 0.0340 | {'sufficient_evidence': 6} |
| 150000 | 100% | 100% | 0.81 | 0.36 | 1.00 | 1.00 | 100% | 10948 | 8.2 | 0.15 | 0.0760 | {'sufficient_evidence': 6} |

### Per scenario

| Budget | Scenario | Expected | Reported | Correct | Completion | Tokens | Tools |
|---|---|---|---|---|---|---|---|
| 12000 | normal-operation | no_incident@None | no_incident@payment-api | yes | sufficient_evidence | 4856 | 4 |
| 12000 | db-connection-pool-exhaustion | connection_pool_exhaustion@database-service | connection_pool_exhaustion@database-service | yes | sufficient_evidence | 6994 | 7 |
| 12000 | deployment-regression | deployment_regression@order-service | deployment_regression@order-service | yes | sufficient_evidence | 5434 | 4 |
| 12000 | downstream-degradation | downstream_degradation@notification-service | other@None | no | iteration_limit | 6864 | 8 |
| 12000 | resource-exhaustion | resource_exhaustion@user-service | resource_exhaustion@user-service | yes | sufficient_evidence | 5830 | 4 |
| 12000 | slow-queries | slow_queries@database-service | slow_queries@database-service | yes | sufficient_evidence | 7032 | 8 |
| 60000 | normal-operation | no_incident@None | no_incident@payment-api | yes | sufficient_evidence | 5774 | 5 |
| 60000 | db-connection-pool-exhaustion | connection_pool_exhaustion@database-service | connection_pool_exhaustion@database-service | yes | sufficient_evidence | 10341 | 7 |
| 60000 | deployment-regression | deployment_regression@order-service | deployment_regression@order-service | yes | sufficient_evidence | 5985 | 5 |
| 60000 | downstream-degradation | downstream_degradation@notification-service | downstream_degradation@notification-service | yes | sufficient_evidence | 18394 | 12 |
| 60000 | resource-exhaustion | resource_exhaustion@user-service | resource_exhaustion@user-service | yes | sufficient_evidence | 6717 | 5 |
| 60000 | slow-queries | slow_queries@database-service | slow_queries@database-service | yes | sufficient_evidence | 11077 | 9 |
| 150000 | normal-operation | no_incident@None | no_incident@payment-api | yes | sufficient_evidence | 6571 | 6 |
| 150000 | db-connection-pool-exhaustion | connection_pool_exhaustion@database-service | connection_pool_exhaustion@database-service | yes | sufficient_evidence | 11505 | 7 |
| 150000 | deployment-regression | deployment_regression@order-service | deployment_regression@order-service | yes | sufficient_evidence | 6801 | 6 |
| 150000 | downstream-degradation | downstream_degradation@notification-service | downstream_degradation@notification-service | yes | sufficient_evidence | 20795 | 13 |
| 150000 | resource-exhaustion | resource_exhaustion@user-service | resource_exhaustion@user-service | yes | sufficient_evidence | 7520 | 6 |
| 150000 | slow-queries | slow_queries@database-service | slow_queries@database-service | yes | sufficient_evidence | 12495 | 11 |

## Retrieval (12 labelled queries, k=3)

| Mode | Recall@3 | MRR |
|---|---|---|
| vector | 0.917 | 0.706 |
| keyword | 0.917 | 0.747 |
| hybrid | 0.917 | 0.720 |

## Memory strategies (each org holds verified memories of 5 past incidents)

| Budget | Strategy | Memory hit@3 | Root cause | Tokens | Tool calls | Completion |
|---|---|---|---|---|---|---|
| 12000 | none | 0% | 83% | 6168 | 5.8 | {'sufficient_evidence': 5, 'iteration_limit': 1} |
| 12000 | flat | 100% | 67% | 6862 | 5.5 | {'sufficient_evidence': 4, 'budget_exhausted': 2} |
| 12000 | hierarchical | 40% | 50% | 6461 | 6.0 | {'sufficient_evidence': 3, 'iteration_limit': 2, 'budget_exhausted': 1} |
| 12000 | banyan | 100% | 67% | 6863 | 5.5 | {'sufficient_evidence': 4, 'budget_exhausted': 2} |
| 20000 | none | 0% | 83% | 7232 | 5.8 | {'sufficient_evidence': 5, 'iteration_limit': 1} |
| 20000 | flat | 100% | 100% | 7524 | 5.5 | {'sufficient_evidence': 6} |
| 20000 | hierarchical | 40% | 67% | 7447 | 6.0 | {'sufficient_evidence': 4, 'iteration_limit': 2} |
| 20000 | banyan | 100% | 100% | 7526 | 5.5 | {'sufficient_evidence': 6} |
| 60000 | none | 0% | 100% | 9726 | 7.2 | {'sufficient_evidence': 6} |
| 60000 | flat | 100% | 100% | 8173 | 6.5 | {'sufficient_evidence': 6} |
| 60000 | hierarchical | 40% | 100% | 9988 | 7.7 | {'sufficient_evidence': 6} |
| 60000 | banyan | 100% | 100% | 8175 | 6.5 | {'sufficient_evidence': 6} |
