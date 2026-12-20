# Integration test report

Actual results from executing `python run_tests.py`.
The test runner starts real independent processes, uses HTTP, and terminates Worker A in T5.

| Test | Expected result | Actual result | Status | Evidence |
|---|---|---|---|---|
| T1 | One task processed and written once | A completed CHECK EMAIL; attempts=1, records=1 | PASS | [tests.jsonl](logs/tests.jsonl) (T1) |
| T2 | Two workers process different tasks concurrently | A and B held different leases concurrently; both results stored once | PASS | [tests.jsonl](logs/tests.jsonl) (T2) |
| T3 | Identical replay changes nothing; conflicting result rejected | HTTP 200 duplicate; HTTP 409 for conflicting result; 3 total records unchanged | PASS | [tests.jsonl](logs/tests.jsonl) (T3) |
| T4 | Expired lease is reassigned; late write rejected | B completed attempt 2 after 5 s lease expiry; late A result rejected (409); one record | PASS | [tests.jsonl](logs/tests.jsonl) (T4) |
| T5 | Stopped A loses lease; B completes task and writes once | A process terminated and health failed; B completed attempt 2; one record | PASS | [tests.jsonl](logs/tests.jsonl) (T5) |
| T6 | Restarted A processes a new task | Restarted A responds to health and completes a new task on attempt 1 | PASS | [tests.jsonl](logs/tests.jsonl) (T6) |
| T7 | Invalid and unknown requests return documented errors | Invalid task returned 400; unknown task and result returned 404 | PASS | [tests.jsonl](logs/tests.jsonl) (T7) |

**Passed: 7/7.**

Raw logs: [API](logs/api.jsonl), [Worker A](logs/worker_A.jsonl), [Worker B](logs/worker_B.jsonl), [restarted A](logs/worker_A_restart.jsonl).

The guarantee applies to the stored result, not exactly-once execution. The API stores state in memory, so an API restart loses tasks and records.
Re-run the tests on the defence computer and keep the resulting logs.
