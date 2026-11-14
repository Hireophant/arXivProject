# Sửa lookup parent — Schema 17, 2026-11-14

Đã sửa hồi quy Schema16: chuỗi `@comment(` nằm trong field hợp lệ không còn bị hiểu là block comment, nên entry con giữ đúng journal/year kế thừa. Không phát hiện hồi quy trong phạm vi kiểm chứng dưới đây.

## Thay đổi

- `src/m2/bib.py`: bỏ cách tìm comment bằng regex toàn text và suy đoán entry trước bằng `rfind('@')`. Thêm `_iter_entry_spans`, dùng chung ranh giới top-level giữa selection và parent lookup. Khi đã vào field/comment, dấu `@` bên trong không tạo entry mới. Không parse mọi record, không tạo bản sao toàn bộ thư viện hoặc index toàn thư viện.
- Parent lookup chỉ trả entry thật, không dùng comment/string/preamble làm parent. Giữ scanners braced/quoted fields, comment và cơ chế phục hồi malformed header hiện có.
- `src/m2/run_m2.py`: schema 16 → 17 để invalidate output cũ.
- `tests/test_m2_parent_lookup_context.py`: thêm 13 ca, gồm literal comment trong braced/quoted fields, biến thể whitespace/case, parent giả trong field/comment, string macro trùng tên parent, end-to-end cùng file/xuyên file và cache migration.
- Cập nhật test migration Schema15 sang parser hiện tại với expected schema17; giữ kiểm tra rebuild/skip/corruption, không bỏ assertion hồi quy.

Không thay đổi M1, hierarchy, macros hoặc normalize trong lượt sửa này. Các thay đổi có sẵn trong working tree được giữ nguyên. Không commit/push.

## Bằng chứng lỗi đã hết

```bibtex
@article{drop,title={Example @comment(unclosed text},year={2020}}
@xdata{parent,journaltitle={Real Journal},year={2021}}
@article{child,title={Child},xdata={parent}}
```

Đối chiếu snapshot Schema16 trước sửa và source Schema17, cả lookup, selector và `process_paper`:

| Giá trị của child | Schema16 | Schema17 |
|---|---|---|
| journal | null | Real Journal |
| year | null | 2021 |

Biber 2.20 `--tool --output-resolve-xdata` exit 0 và xác nhận metadata kế thừa. Fixture được giữ nguyên; không thêm dữ liệu thiếu hoặc hardcode key.

## Kiểm tra cuối

- Full suite `tests/test_m2*.py`: **718 passed, 156 subtests passed, 3 skipped**. Ba skip legacy schema6/7/10 thiếu snapshot, giữ lý do minh bạch.
- Fresh corpus cùng preparation, 8 workers, force và Parquet: **1667 fresh, 0 skipped, 0 paper-task failures**, 2226 versions.
- **1399 export-ready, 783918 elements, 983881 hierarchy edges, 62732 bibliography rows**. Giữ 10378 unresolved citation key-version; 1803 parsed, 319 partial, 1 version failed cũ, 91 empty và 12 blocked. Không gọi mọi version thành công.
- So Schema16: **0 publication đổi artifact, 0 đổi trạng thái**. Giữ đủ 160 bibliography rows và các kết quả dedup đã sửa trên corpus.
- 5001 artifacts trong audit đại diện: SHA256/count/bytes đúng; không thấy duplicate IDs/keys, dangling edge, multiple parents hoặc cycle/disconnected graph trong kiểm tra.
- Parquet multiset khớp ready JSONL: **639649 elements, 797350 hierarchy, 55459 bibliography**.
- Tất cả 6 lượt benchmark đều fresh đủ dữ liệu; **30006 artifact hashes** khớp inventory và output fresh đúng.
- Migration dùng output Schema16 thật từ snapshot cũ: rebuild sang17 và sửa metadata → resume skipped → artifact hỏng được rebuild → resume skipped. Có thêm test portable tạo cache đầy đủ ở schema16, không chỉ mock stats hỏng.

## Benchmark trước/sau

Ba cặp chạy, thứ tự 16→17, 17→16, 16→17; cùng máy/Python/preparation/8 workers/force/Parquet, output riêng. Không chạy audit nặng trong khi benchmark.

| Median | Schema16 | Schema17 | Thay đổi |
|---|---:|---:|---:|
| Parse | 11.884 s | 11.815 s | −0.58% |
| Export | 4.492 s | 4.475 s | −0.38% |
| Total | 16.316 s | 16.358 s | +0.26% (+0.042 s) |
| Peak RSS | 1163.562 MiB | 1126.250 MiB | −3.21% |

Không có mức tăng thời gian nhất quán qua cả ba cặp; số đo total vẫn được công bố đầy đủ. Median total là median của từng lượt total, không phải tổng hai median parse/export. Đây là hiệu năng tương đương trong các lượt đo, không bảo đảm mọi lần chạy đều nhanh hơn.

Selector anthology.bib **48000806 bytes**, 54 cited keys: giữ đúng **14 records**; median 3 lượt **0.4624 s → 0.4686 s**, chênh khoảng 0.0062 s. Vẫn lọc trước khi parse, không parse toàn bộ thư viện. Không giấu chênh lệch nhỏ này hoặc gọi selector nhanh hơn.

## Evidence và giới hạn

Evidence tại `data/m2_comparison_20261111/fix_schema17_20261114/`:

- `regression_before_after.json`: Biber, before/after lookup và process_paper.
- `real_schema16_cache_migration.json`.
- `full_audit.json`: counts, graph, artifact inventory, diff và Parquet.
- `benchmark_trials.json`, `benchmark_medians.json`, `benchmark_outputs_verified.json`.
- `selector16.json`, `selector17.json`, `source_hashes.json`, `changes_from_schema16.patch`, `summary.json`.

Source snapshot trước sửa: `/tmp/m2_snapshot_schema16_before_lookup_fix_20261114`. Fresh/benchmark outputs: `/tmp/m2-review-20261114/benchmark17/`.

Lỗi sửa lần này được chứng minh bằng fixture, không gán cho paper nào trong corpus khi chưa có bằng chứng. Kết luận giới hạn ở tests/corpus/môi trường đã kiểm tra; không cam kết tuyệt đối hết mọi lỗi trên nguồn TeX khác hoặc tốc độ giống hệt trên Colab.

## Kiểm tra sau dọn file, trước commit/push

Đã dọn script benchmark/audit dùng một lần, patch tạm, review trung gian, cache Python, môi trường test tạm và output smoke-test cũ; giải phóng khoảng 669 MiB. Giữ nguyên ZIP gốc, nguồn/recovery, evidence và regression tests. Các đường dẫn `/tmp` trong báo cáo là vị trí của lượt kiểm chứng tại thời điểm chạy, không phải thành phần cần đưa vào Git.

Chạy lại **toàn bộ `tests/`** trên source bàn giao: **758 passed, 163 subtests passed, 4 skipped**, không failures. Dùng corpus đã giữ qua một liên kết tạm cho các integration tests rồi tự xoá liên kết. Bốn skip là thiếu output snapshot schema6/7/10/15; regression mới và test cache schema16→17 vẫn chạy. Không đưa corpus, cache hoặc artifact benchmark vào commit.
