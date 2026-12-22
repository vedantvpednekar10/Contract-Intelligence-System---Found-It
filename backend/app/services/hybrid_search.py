"""BM25 and reciprocal rank fusion over the same passage IDs as BGE."""
from collections import Counter, defaultdict
from math import log1p
import re

STOP = set("a an the and or of to for with in on at by how what why when where who "
           "can could should would is are was were be do does did i my we you".split())


def terms(text):
    return [word for word in re.findall(r"[^\W_]+", text.casefold()) if word not in STOP]


class BM25:
    def __init__(self, passages):
        self.postings = defaultdict(list)
        self.lengths = []
        for index, (_, text, *_) in enumerate(passages):
            words = terms(text)
            self.lengths.append(len(words))
            for word, count in Counter(words).items():
                self.postings[word].append((index, count))
        self.average = sum(self.lengths) / max(1, len(self.lengths)) or 1

    def rank(self, query):
        scores = defaultdict(float)
        coverage = Counter()
        n = len(self.lengths)
        k, b = 1.2, 0.75
        for word in dict.fromkeys(terms(query)):
            matches = self.postings.get(word, ())
            weight = log1p((n - len(matches) + 0.5) / (len(matches) + 0.5))
            for index, count in matches:
                coverage[index] += 1
                norm = 1 - b + b * self.lengths[index] / self.average
                scores[index] += weight * count * (k + 1) / (count + k * norm)
        return sorted(scores, key=lambda i: (-coverage[i], -scores[i], i))


def fuse(semantic, lexical, limit):
    scores = defaultdict(float)
    for ranking in (semantic, lexical):
        for rank, index in enumerate(ranking[:100], 1):
            scores[index] += 1 / (60 + rank)
    return sorted(scores.items(), key=lambda pair: -pair[1])[:limit]
