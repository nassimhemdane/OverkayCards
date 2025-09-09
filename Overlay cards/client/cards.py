import random
from typing import List, Optional


# Default deck: standard 52-card poker deck (codes like AS, 10H, QC).
_RANKS = ["A"] + [str(i) for i in range(2, 11)] + ["J", "Q", "K"]
_SUITS = ["S", "H", "D", "C"]  # Spades, Hearts, Diamonds, Clubs
DEFAULT_CARDS: List[str] = [f"{r}{s}" for s in _SUITS for r in _RANKS]


class Deck:
    def __init__(self, cards: Optional[List[str]] = None) -> None:
        self.cards = list(cards) if cards else list(DEFAULT_CARDS)

    def draw(self) -> str:
        # Equiprobable draw with replacement (no depletion tracking)
        return random.choice(self.cards)


class Hand:
    def __init__(self, deck: Deck, init_size: int = 3, max_size: int = 15) -> None:
        self.deck = deck
        self.max_size = max_size
        self.cards: List[str] = []
        # Start with a filled hand
        for _ in range(max(0, min(init_size, self.max_size))):
            self.cards.append(self.deck.draw())

    @property
    def size(self) -> int:
        return len(self.cards)

    def draw(self) -> bool:
        if self.size >= self.max_size:
            return False
        self.cards.append(self.deck.draw())
        return True

    def discard(self, index: int) -> bool:
        if 0 <= index < self.size:
            del self.cards[index]
            return True
        return False

    def to_list(self) -> List[str]:
        return list(self.cards)

    def resize(self, new_size: int) -> None:
        new_size = max(0, min(self.max_size, int(new_size)))
        if new_size == self.size:
            return
        if new_size < self.size:
            # Truncate from the end
            self.cards = self.cards[:new_size]
        else:
            # Add draws to reach the new size
            for _ in range(new_size - self.size):
                self.cards.append(self.deck.draw())
