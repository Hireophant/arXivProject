# Xác minh hai sửa cuối — 12/11/2026

**Kết luận: hai lỗi đã được sửa trong kiểm chứng trên nguồn thật và corpus 1.667 bài. Không phát hiện regression ngoài thay đổi cần thiết trong ba bảng JSONL của corpus được đối chiếu. Phép đo cùng cấu hình không ghi nhận suy giảm hiệu năng.**

Không sửa parser trong lượt kiểm tra này.

## Bằng chứng chức năng

- **2606.16709:** phục hồi đúng **6 list / 20 item** từ 5 / 18. Không còn hai sentence thô bắt đầu bằng \item. Source có \lstinline[language=c]!...! được đọc đúng options và delimiter.
- **2606.16683:** dùng bản sao output thật schema 6 còn 20 sentence References lỗi. Resume mặc định trả `ok` và rebuild thành schema **7**, không còn sentence chứa \bibitem. Resume tiếp theo trả `skipped`.
- Test suite liên quan: **123 passed, 13 subtests passed**. Các test cache baseline thật không bị skip vì preparation và baseline đều hiện diện.

## Kiểm toàn corpus

Tự chạy fresh trước/sau trên cùng preparation, dependency và 8 workers; không dùng số đo benchmark Colab để so với máy local.

Baseline trước đúng hai sửa được dựng trong bản sao tạm: bỏ helper inline-code mới, khôi phục regex/nhánh bảo vệ inline code trước sửa, schema 7 → 6. Xác nhận cả ba JSONL của **toàn bộ 1.667 paper** trong baseline tái chạy khớp kết quả fresh semantic của lần review trước. Không rollback source workspace.

Sau sửa:

- Đủ 1.667 paper, tất cả freshly processed, không dùng parsed cache trong fresh run.
- Chỉ **2606.16709** đổi elements/hierarchy: 396 → 399 elements, đúng thêm một list và hai item.
- **1.666 paper còn lại giữ nguyên cả ba JSONL** so với baseline ngay trước hai sửa.
- BibTeX JSONL của toàn corpus giữ nguyên.
- Version status/export readiness không đổi; vẫn 1.384 publication qua gate hiện tại.
- **5.001 hash/inventory** khớp; không phát hiện duplicate ID/key, dangling edge, multiple parent, disconnected node hoặc cycle trong các phép kiểm đã chạy.
- Không có sentence chứa \bibitem trong output fresh.
- Parquet khớp toàn bộ JSONL của tập export-ready: **633.331 elements, 789.930 hierarchy edges, 54.732 BibTeX**.

Điều này xác nhận không có thay đổi ngoài paper mục tiêu trong các bảng được so. Không suy ra mọi semantic vốn có của corpus đã được kiểm thủ công hoặc accuracy là 100%.

## Hiệu năng trước/sau

Một cặp fresh run trên cùng máy/môi trường, 1.667 bài, 8 workers, force=True, cùng handoff export:

| Chỉ số | Trước hai sửa | Sau hai sửa |
| --- | ---: | ---: |
| Parse | 10,869 s | 10,858 s |
| Export | 4,403 s | 4,402 s |
| Parse + export | 15,272 s | 15,260 s |
| Peak process-tree RSS của parse | 1.174,078 MiB | 1.170,516 MiB |

Chênh lệch nhỏ, không gọi là tăng tốc có ý nghĩa; không ghi nhận giảm hiệu năng trong phép đo này. Peak RAM không bao gồm export.

Đo thêm cache verification/resume trên toàn 1.667 paper với cùng 8 workers, process_paper không force:

- Trước: **2,890 s**, 1.667/1.667 skipped.
- Sau: **2,809 s**, 1.667/1.667 skipped.

Boundary resume: discover papers ngoài timer; worker startup/exit và process_paper cache verification trong timer; không gồm export. Không gọi số đo này là toàn thời gian notebook hoặc benchmark Colab.

## Bằng chứng lưu trong workspace

- `data/m2_comparison_20261111/latest/review_two_fixes_20261112.json`: full-run diff, hash/tree/Parquet checks và fresh performance.
- `data/m2_comparison_20261111/latest/review_two_fixes_probes_20261112.json`: test count, resume performance và probe migration schema trên bài thật.

Output kiểm mới: `/tmp/m2-audit/review-two-fixes-20261112/after-run/full`. Baseline đối chiếu và logs cũng nằm trong thư mục review-two-fixes-20261112. Không commit/push hoặc thay đổi source người dùng.
