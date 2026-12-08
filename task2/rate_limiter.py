from collections import defaultdict, deque


def is_allowed(window, time, limit, width):
    """Drop expired times, then accept if the window still has room."""
    while window and window[0] <= time - width:
        window.popleft()

    if len(window) < limit:
        window.append(time)
        return True

    return False


def rejected(timestamps, N, W):
    """Return indices of rejected requests under one shared limit."""
    window = deque()
    rejected_indices = []

    for index, time in enumerate(timestamps):
        if not is_allowed(window, time, N, W):
            rejected_indices.append(index)

    return rejected_indices


def rejected_per_client(requests, N, W):
    """Return indices of rejected requests, with a separate limit per client."""
    windows = defaultdict(deque)
    rejected_indices = []

    for index, (client_id, time) in enumerate(requests):
        if not is_allowed(windows[client_id], time, N, W):
            rejected_indices.append(index)

    return rejected_indices
