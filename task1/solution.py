def solution(rules):
    """Return the hidden word described by the rules, or "IMPOSSIBLE"."""
    next_letter = {}
    previous_letter = {}
    letters = set()

    for rule in rules:
        parts = rule.split(">")
        if len(parts) != 2 or len(parts[0]) != 1 or len(parts[1]) != 1:
            return "IMPOSSIBLE"

        left, right = parts
        if left == right:
            return "IMPOSSIBLE"

        # A letter can only be followed by one particular letter.
        if left in next_letter and next_letter[left] != right:
            return "IMPOSSIBLE"

        # A letter can only come after one particular letter.
        if right in previous_letter and previous_letter[right] != left:
            return "IMPOSSIBLE"

        next_letter[left] = right
        previous_letter[right] = left
        letters.add(left)
        letters.add(right)

    # The word starts at the only letter with nothing before it.
    starts = [letter for letter in letters if letter not in previous_letter]
    if len(starts) != 1:
        return "IMPOSSIBLE"

    # Follow the chain from the start and make sure every letter is used.
    word = []
    current = starts[0]
    while current is not None:
        word.append(current)
        current = next_letter.get(current)

    if len(word) != len(letters):
        return "IMPOSSIBLE"

    return "".join(word)
