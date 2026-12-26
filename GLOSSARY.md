# Glossary

The words PrivateRAG uses, in code, interface and docs, with one meaning each.

| Term | Meaning |
|---|---|
| Document | A PDF the user uploaded. |
| Page | One page of a document, numbered from 1 in PDF order (not the printed page label). |
| Chunk | A short piece of one page's text; the unit that is searched and cited. A chunk never spans two pages. |
| Chat (session) | One conversation: its messages and its scope. |
| Message | One question or one answer in a chat. A question is typed, spoken (voice) or asked about an image. |
| Scope | The documents a chat may answer from. An empty scope means a normal chat without documents. |
| Passage | A chunk returned by retrieval for a question, shown to the model with a number. |
| Citation | A `[n]` marker in an answer that points to passage n, and so to one document and page. |
| Source drawer | The panel that shows a cited page with the cited passage highlighted. |
| Retrieval | Finding the passages for a question. |
| Hybrid search | Retrieval that combines keyword search (BM25) and meaning search (embeddings). |
| Rerank score | How relevant the reranker judges a passage to the question. |
| Refusal | The fixed reply "I couldn't find this in your documents." given instead of an answer. |
| Refusal threshold | The rerank score below which the app refuses without asking the model. |
| Grounded answer | An answer written only from the passages, with citations. |
| Indexing | Turning an uploaded document into chunks that can be searched. A document is processing, ready or failed. |
| Transcript | The text of a spoken question, editable before it is sent. |
| Test set | The fixed questions, reference answers and gold pages used for evaluation. |
| Gold page | The page that contains a question's answer. |
| Unanswerable question | A test question the documents do not answer; the right reply is a refusal. |
| Setup | One retrieval configuration compared in the evaluation (chunking + search + reranking). |
| Hit@k | Share of questions with a passage from a gold page in the top k. |
| MRR | Mean reciprocal rank: the average of 1 / (position of the first gold passage). |
| Faithful | An answer whose claims are all supported by its passages. |
| Correct | An answer that states the key facts of the reference answer. |
| False refusal | A refusal to an answerable question. |
| Judge | The local model that marks answers faithful and correct. |
| Judge agreement | How often the judge's marks match a person's marks on the same answers. |
| Report | A JSON file in `api/reports/` written by an evaluation script. |
| Showcase | The public, recorded demo build that runs without a backend. |
