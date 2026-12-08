# Linking external citations (reference example)

[`link_external.py`](link_external.py) is a reference implementation for
applications that read relations indexes. **It is not part of the public API
and has no compatibility guarantee.** It is not importable from `jlegal_okf`
and adds no CLI command. Copy and adapt it; do not depend on it.

The two XML files are entirely invented laws, 甲法 (citing) and 乙法 (cited),
with invented numbers. They are not legal sources.

## What it does

An `external` record in `derived/relations.json` holds another law's title and
article numbers exactly as cited. The index cannot say which law or version is
meant; that depends on what the application holds. The example therefore takes
the bundles the caller has chosen, one law version each, and links rule `X1`
citations (one article, or two joined by 及び) to articles in them:

1. It validates every bundle with `validate_okf()` before reading any of them.
2. A cited bundle is a candidate when its `LawTitle` equals the cited title
   exactly and its acquisition `official_law_id` differs from the citing
   bundle's. A bundle without a title or an `official_law_id` is never a
   candidate.
3. With exactly one candidate, it looks for the main-provision article with the
   cited number and branch, using the extractor's own helpers
   (`src/jlegal_okf/relations.py` `main_articles`) rather than parsing numbers
   itself. One active article gives a link to its canonical node.
4. Otherwise the citation is shown as text, with a reason.

It never chooses a version by date, by argument order, or by any other guess.
Bundles of the same law version with identical canonical corpora count once;
bundles of the same version with different corpora, for example compiled with
different recipes, make the citation ambiguous.

## Output

One record per external citation, in index order:

| Key | Meaning |
| --- | --- |
| `rule_id`, `surface`, `evidence`, `law_title`, `article`, `branch` | Copied from the index. |
| `status` | `linked` or `text`. |
| `reason` | `LINKED`, `NO_BUNDLE`, `AMBIGUOUS_BUNDLE`, `NO_ARTICLE`, `AMBIGUOUS_ARTICLE`, `INACTIVE_ARTICLE`, or `RANGE_NOT_EXPANDED` (every `X2` range, for now). |
| `display` | The cited title followed by `surface`, for showing the citation as text. It is a label, not a quotation: for the second article of 「乙法第三条及び第四条」 it is 「乙法第四条」, which does not occur in the source. Use `evidence` and the citation's title positions to quote the source. |
| `target` | `null`, or the linked node's `law_id`, `node_id`, `version_id`, `locator`, and the bundle's `official_law_id` and `source_sha256`. |

Ambiguity is decided before deletion: if two articles share the cited number
and one is deleted, the result is `AMBIGUOUS_ARTICLE`, not a link to the other.

## Running it

From a checkout, compile and export both invented laws (they carry no law ID in
the XML, so pass one as the mapping), then run the example:

```bash
work_dir="$(mktemp -d)"
for name in referring_law:SyntheticReferring cited_law:SyntheticCited; do
  file="${name%%:*}"; id="${name##*:}"
  printf '{"law_id": "%s"}\n' "$id" > "$work_dir/$file.mapping.json"
  jlegal compile "examples/external_citations/$file.xml" --adapter egov_xml \
    --mapping "$work_dir/$file.mapping.json" --corpus-id "$file" --out-dir "$work_dir/$file.corpus"
  jlegal export-okf --corpus "$work_dir/$file.corpus/corpus.jsonl" \
    --manifest "$work_dir/$file.corpus/manifest.json" \
    --source "examples/external_citations/$file.xml" --out-dir "$work_dir/$file.bundle"
done
python examples/external_citations/link_external.py \
  "$work_dir/referring_law.bundle" "$work_dir/cited_law.bundle"
```

The acceptance test `tests/test_external_citations_example.py` runs the same
code and checks every record against hand-written expectations, including the
cases where no bundle, an ambiguous bundle, a missing article, a deleted
article, or the citing law itself is involved.

## Not covered yet

Ranges (`X2`) are not expanded, and differences between versions of the cited
law are not compared. The index's `ruleset` is still the provisional `1-dev`;
see the [known limitations](../../docs/known-limitations.md#6-relations-index).
