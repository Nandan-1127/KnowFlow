# Vector Search and Retrieval Methods

This note explains how a retrieval engine finds passages that match a question. It covers embeddings, cosine similarity, keyword scoring, and the ways the two families of methods are combined.

## Embeddings

An embedding turns a piece of text into a list of numbers called a vector. Texts with similar meaning should end up close together in vector space. A trained neural encoder learns this from large amounts of text. A cheaper alternative is a hashed embedding, which maps each word to a fixed position in the vector with a hash function. A hashed embedding is fast and deterministic, but it only captures word overlap and cannot understand that "cost" and "price" are related.

## Cosine similarity

Dense retrieval compares the query vector with every chunk vector using cosine similarity. Cosine similarity measures the angle between two vectors, so it ignores their length. A score of 1 means the vectors point in the same direction, 0 means they are unrelated, and negative values mean they point apart. When vectors are normalised to unit length, cosine similarity is simply the dot product.

## BM25 keyword retrieval

BM25 scores a passage by the query words it contains. Rare words count for more than common words, which is the idea behind inverse document frequency. The term frequency component rewards repeated words, but with diminishing returns controlled by a parameter usually called k1. A second parameter, b, normalises for passage length so that long passages are not favoured only for being long. BM25 is excellent at exact names, codes and technical terms.

## Dense versus keyword retrieval

Dense retrieval finds passages that mean the same thing even when they use different words. Keyword retrieval finds passages that contain the exact words of the query. Each fails where the other succeeds. A dense method can miss a rare identifier, and BM25 can miss a paraphrase. For that reason production systems rarely rely on only one of them.

## Hybrid retrieval

Hybrid retrieval blends the dense score and the BM25 score into one number. Both scores are first scaled to a common range, then combined with a weight. A weight of 0.5 treats both methods equally, and moving the weight towards dense favours meaning over exact words. Tuning this weight on a labelled dataset is better than guessing it.

## Reciprocal Rank Fusion

Reciprocal Rank Fusion, or RRF, combines rankings instead of scores. Each passage receives 1 divided by the sum of a constant k and its rank in each list, and the contributions are added up. The constant is commonly 60. Because RRF only looks at positions, it needs no score normalisation, and it is robust when the two methods produce scores on very different scales.

## Metadata filters

Before scoring, the candidate pool can be narrowed by document, section or page range. Filtering first makes retrieval faster and keeps the evidence inside the part of the knowledge base the user cares about.
