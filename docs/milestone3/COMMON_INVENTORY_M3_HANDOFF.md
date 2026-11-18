# M3 common inventory handoff

Generated 2026-11-19 from the 12 locally staged account packs.
This summary contains no Drive share URLs or local source paths.

## Overall status

- Assigned publications: 20,000; unique arXiv IDs: 20,000.
- Account packs verified: 12/12.
- M1 readiness: READY=17,288; READY_EMPTY=2,675; MISSING_M1=37.
- M2: EXPORT_READY=18,902; EXCLUDED=1,098.
- M2 exclusion reasons: unresolved_citations=717; partial_version=260; gate_not_passed=110; failed_version=11.
- Preliminary manual-candidate filter (M1 available, M2 export-ready, at least 20 BibTeX entries): 15,117 publications.

## Per-account counts

| Owner | Account | Assigned | M1 READY | M1 READY_EMPTY | M1 MISSING | M2 export-ready | M2 excluded | Manual-filter eligible |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Danh | acc01 | 1,667 | 1,434 | 231 | 2 | 1,596 | 71 | 1,287 |
| Danh | acc02 | 1,667 | 1,433 | 230 | 4 | 1,567 | 100 | 1,254 |
| Danh | acc03 | 1,666 | 1,425 | 239 | 2 | 1,581 | 85 | 1,267 |
| Khanh | acc01 | 1,667 | 1,433 | 231 | 3 | 1,568 | 99 | 1,294 |
| Khanh | acc02 | 1,667 | 1,457 | 207 | 3 | 1,566 | 101 | 1,284 |
| Khanh | acc03 | 1,666 | 1,438 | 223 | 5 | 1,562 | 104 | 1,208 |
| Khang | acc01 | 1,667 | 1,380 | 286 | 1 | 1,597 | 70 | 1,260 |
| Khang | acc02 | 1,667 | 1,421 | 244 | 2 | 1,602 | 65 | 1,195 |
| Khang | acc03 | 1,666 | 1,423 | 240 | 3 | 1,582 | 84 | 1,204 |
| Nguyen | acc01 | 1,667 | 1,492 | 169 | 6 | 1,560 | 107 | 1,262 |
| Nguyen | acc02 | 1,667 | 1,485 | 178 | 4 | 1,572 | 95 | 1,331 |
| Nguyen | acc03 | 1,666 | 1,467 | 197 | 2 | 1,549 | 117 | 1,271 |

## Handoff notes

- The 37 M1 MISSING_M1 publications need follow-up. Keep them distinct from verified-empty reference lists.
- M2 exclusions are not automatically permanent removals. Review their recorded reason before final eligibility decisions.
- The manual-filter count is a candidate-pool estimate, not an annotation assignment or a locked selection.
- Khang can use this summary to coordinate pool and split requirements. The 20,000-row detail inventory is stored locally at `data-M3/workspace/source-inspection/common_inventory.csv` and is Git-ignored because it contains per-publication source data. Transfer it through an approved private team location before Khang locks a selection that needs per-publication counts.
- The detail inventory has 20,000 rows and 16 columns, all ASCII-only. SHA-256: `95de12e24b0957bbe000fd04bfd4a916208a0f950a159f236c52a40aab079075`.
- This handoff is not the unified immutable corpus snapshot, nor a selection/split manifest. The 12 account packs were verified individually; cross-pack schema/key/FK verification remains outstanding.
