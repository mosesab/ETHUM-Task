from rate_limiter import rejected, rejected_per_client


def test_part_a_example_one():
    assert rejected([1, 1, 1, 2, 3, 4, 5, 6], N=3, W=3) == [3, 4]


def test_part_a_example_two():
    assert rejected([10, 11, 12, 13, 14, 20], N=2, W=5) == [2, 3, 4]


def test_part_b_example():
    requests = [("a", 1), ("b", 1), ("a", 2), ("a", 3), ("b", 3), ("a", 7)]
    assert rejected_per_client(requests, N=2, W=5) == [3]


def test_empty_input():
    assert rejected([], N=3, W=5) == []
    assert rejected_per_client([], N=3, W=5) == []


def test_request_exactly_one_window_old_is_expired():
    assert rejected([1, 4, 4], N=1, W=3) == [2]


def test_rejected_requests_do_not_count():
    assert rejected([1, 2, 2, 2, 5], N=2, W=3) == [2, 3]


def test_zero_limit_rejects_everything():
    assert rejected([1, 2, 3], N=0, W=5) == [0, 1, 2]
    assert rejected_per_client([("a", 1), ("b", 2)], N=0, W=5) == [0, 1]


def test_zero_window_accepts_all_within_limit():
    assert rejected([5, 5, 5], N=1, W=0) == []


def test_clients_do_not_share_a_limit():
    requests = [("c1", 1), ("c2", 1), ("c1", 1), ("c2", 1), ("c1", 2)]
    assert rejected_per_client(requests, N=2, W=10) == [4]


def test_large_input_runs_in_linear_time():
    requests = [(f"client_{i % 10000}", i // 10000) for i in range(100000)]
    result = rejected_per_client(requests, N=5, W=100)
    assert len(result) == 50000
