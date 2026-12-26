# Roadmap

Nothing on this page is implemented. The order is a proposal.

| Topic | Why | Prerequisite |
| --- | --- | --- |
| Test of `S4HANAAdapter` in an SAP sandbox | the adapter was only tested with scripted HTTP responses | access and approval of a system owner |
| MeLo-ID format rule | length and character set are documented | access to the current edition of the technical rule |
| Time slices per object | IS-U keeps many objects historically | change of the snapshot model |
| Several partners per contract account, partner roles | closer to IS-U | extension of the model and of the rules |
| Single sign-on (OIDC) and multi-factor login | required in most companies | identity provider |
| Rate limit per IP address | login lock works per account only | reverse proxy or gateway |
| File parsing in the worker | large workbooks block a request for seconds | upload storage |
| Evaluation of semantic matching | optional and never tested with a real model | labelled pairs, model download |
| Incremental assessment | only changed records would be checked | dependency tracking between records |
