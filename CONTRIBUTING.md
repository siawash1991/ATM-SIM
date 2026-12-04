# Contributing

Thanks for helping. Keep changes small, tested and honest about their limits.

1. Open an issue first for anything bigger than a bug fix, so the design fits [docs/concept.md](docs/concept.md).
2. Run the tests: `python3 -m unittest discover -s tests`. New logic gets one test that fails if the logic breaks.
3. Core stays standard-library Python. A new dependency needs a reason in the PR and a compatible licence
   (Apache-2.0 compatible; LGPL libraries only as optional imports).
4. Never commit downloaded data or generated runs (see [DATA.md](DATA.md)).
5. Mark deliberate simplifications in code with a short comment naming the limit and the upgrade path.
6. Results that change a metric must say which scenarios and seeds were used.

By submitting a contribution you agree it is licensed under the Apache License 2.0 (section 5 of [LICENSE](LICENSE)).
Be respectful; harassment is not tolerated.
