# Kiểm tra sau sửa schema 8 — 12/11/2026

Đã kiểm tra code hiện tại bằng fresh run đủ 1.667 publication, cùng preparation, Python environment và 8 workers. Không sửa code parser trong lượt review này.

## Kết quả các mục đã yêu cầu

- **Cache:** PARSER_SCHEMA_VERSION=8. Sao chép output schema 7 thật của 2606.16433, chạy force=False: status=ok, schema được cập nhật thành 8, công thức thiếu dấu đóng được sửa. Lần resume tiếp theo status=skipped. Test migration schema 6 cũng qua.
- **Harvmac 2606.15794:** không còn node chứa lref; elements distinct 597 → 571, bibliography giữ nguyên 25 entry. Tổng formula trước dedup vẫn 178 qua hai version, section vẫn 10. Bibliography được lấy từ raw text trước adaptation nên không bị mất khi definitions bị loại khỏi body.
- **Selector:** anthology.bib của 2606.15815 có 48.000.806 byte, 54 cited keys trong source. Ba lượt select_entries: 0,066521 / 0,065690 / 0,068515 giây; median 0,066521 giây, so với median bản trước 1,014371 giây. Đây là phép đo selector riêng, raw input đã ở trong memory. Anthology cung cấp 14 entry; bibliography tổng của paper gồm cả custom.bib được giữ nguyên. Các bibliography 2606.16149, 2606.16428 và 2606.16852 giống output bản trước đã khôi phục entry.

## Kiểm tra hồi quy

- 259 tests passed và 17 subtests passed trong các nhóm đã chạy, không skip. Nhóm migration dùng baseline và preparation thật có sẵn. Các lỗi môi trường thiếu requests, quyền đọc tiến trình và đường dẫn /var symlink đã được xử lý bằng dependency có sẵn, quyền chạy sampler, và TMPDIR=/private/tmp; rerun đều qua.
- Fresh run: 1.667 freshly processed; 1.390 export-ready. Version states: 1.792 parsed, 330 partial, 1 failed, 91 empty_no_tex, 12 blocked_input. Không đổi trạng thái so với lần review trước.
- So với output sau lần sửa trước, chỉ 2606.15794 đổi elements/hierarchy do bỏ definitions; bibliography của cả 1.667 paper giống hệt. Toàn bộ ba JSONL của 1.666 paper khác giống hệt.
- 5.001 artifact hash/count/bytes khớp. Các kiểm tra duplicate ID/key, dangling edges, multiple parents, cycle và disconnected node không phát hiện lỗi.
- Không có sentence chứa bibitem trong scan toàn corpus.
- Handoff Parquet khớp multiset JSONL của các paper ready: 636.634 elements, 794.302 hierarchy edges, 54.969 bibliography rows.
- Local fresh run parse 11,399 giây, export 4,836 giây, tổng 16,236 giây, peak parse RSS 1.144,047 MiB. Lần trước cùng điều kiện: 11,531 / 4,632 / 16,163 giây, peak 1.206,906 MiB. Một cặp đo không chứng minh tăng/giảm hiệu năng nhỏ; không thấy mức chậm lớn trong lượt này. Đây không phải số đo Colab.

## Kết luận có giới hạn

Các lỗi cụ thể của prompt vừa rồi đã được sửa trên nguồn thật. Chưa phát hiện hồi quy mới trong các phép kiểm trên. Không khẳng định toàn corpus sạch mọi lỗi semantic: các partial/failed/blocked đã có vẫn còn, và phép so sánh output không thay thế annotation thủ công từng bài. Selector hiện dùng heuristic vị trí dòng thay cho lexical span scanner đã đề xuất; corpus này và tests đã chạy không ghi nhận entry bị mất, nên không gán thêm lỗi paper chỉ từ nhận xét thiết kế đó.

Bằng chứng máy đọc:

- data/m2_comparison_20261111/remaining_20261112/review_schema8_20261112.json
- data/m2_comparison_20261111/remaining_20261112/review_schema8_probes_20261112.json

Fresh output: /tmp/m2-audit/recheck-schema8. Không commit/push trong lượt này.
