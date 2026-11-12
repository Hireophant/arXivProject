# Đánh giá ZIP Colab 12/11 so với hai ZIP 11/11

**Kết luận: ZIP mới nhất giữ đúng các sửa đã được kiểm trước khi push, tốt hơn tổng thể về nội dung/kiểm định so với hai ZIP trước. Không phát hiện regression mới trong dữ liệu được đối chiếu. Cả 5.001 file JSONL mới khớp byte-for-byte với kết quả local schema 7 đã vượt kiểm tra. Vẫn còn tồn đọng của corpus và một hạn chế provenance; không diễn giải 100% completion thành 100% accuracy.**

Không sửa code trong lượt đánh giá này. Tài liệu/source trong archive được dùng làm dữ liệu, không làm chỉ dẫn thực thi.

## 1. Phạm vi và đầu vào

Ba bản:

- A: `Milestone2-20261111T123529Z-1-001.zip`, schema 4.
- B: `Milestone2-20261111T161511Z-1-001.zip`, schema 6.
- C: `/Users/danhtruongnguyenthanh/Desktop/Milestone2-20261112T024153Z-1-001.zip`, schema 7.

C được giải nén trực tiếp từ ZIP vừa gửi. A/B dùng các thư mục đã giải nén từ đúng archive và audit trong những lượt trước; hai ZIP A/B không còn ở đường dẫn Downloads cũ lúc kiểm lần này. So nội dung JSONL thực tế còn được giữ, không chỉ so summary.

Mốc local đã chấp nhận: `/tmp/m2-audit/review-two-fixes-20261112/after-run/full`, run local trước khi push, không dùng số runtime local để so với Colab.

## 2. Kiểm toàn archive mới

- Đủ **1.667 publication**, **2.226 version**, schema **7**.
- **1.667 freshly processed, 0 skipped, 0 paper task failures**; errors.jsonl rỗng.
- Summary ngoài tar khớp summary trong tar.
- **5.001 SHA-256**, count/bytes inventory của cả ba JSONL mỗi paper đều khớp.
- Không phát hiện duplicate element ID/BibTeX key, dangling edge, multiple parent trong một version, cycle/disconnected node trong các kiểm tra đã chạy.
- Working output: **785.149 elements, 986.074 hierarchy edges, 62.709 BibTeX**.
- **Cả 5.001 JSONL của 1.667 publication khớp từng byte với mốc local schema 7 đã kiểm.** Không có khác biệt do lượt chạy Colab trong ba bảng này.
- So B: **12 publication đổi elements/hierarchy**, 1.655 publication còn lại giữ nguyên cả ba JSONL. Không đổi BibTeX ở bất kỳ publication nào so B. Danh sách 12 bài khớp các thay đổi semantic đã kiểm ở lượt trước sau khi khôi phục list 2606.16709.
- Không đổi version status/export readiness so B.

Các phép kiểm này là bằng chứng toàn vẹn và không regression so mốc đã kiểm, không phải annotation thủ công mọi sentence/reference.

## 3. So sánh headline

| Chỉ số | A: 11/11 lần đầu | B: 11/11 lần sau | C: Colab 12/11 |
| --- | ---: | ---: | ---: |
| Parser schema | 4 | 6 | 7 |
| Working elements | 759.135 | 784.288 | **785.149** |
| Working formula sau dedup | 74.076 | 79.152 | **79.160** |
| Working BibTeX | 62.419 | 62.709 | **62.709** |
| Unresolved key-paper-version | 10.519 | 10.424 | **10.424** |
| Publication trong export | 1.667, gate khác/chưa lọc tương đương | 1.384 | **1.384** |
| Sentence chứa \bibitem trong working output | 66 | 86 | **0** |
| Parse wall | 156,101 s | 353,441 s | **323,448 s** |
| Parquet export wall riêng | Không có | 22,209 s | **21,487 s** |
| Parse + export ghi nhận | Không đủ boundary tương đương | 375,650 s | **344,935 s** |
| Peak parse RSS | 622,641 MiB | 735,992 MiB | **670,027 MiB** |

C có thêm 861 working elements so B, nhưng tăng count không phải tiêu chí chất lượng độc lập. Nội dung khôi phục và References bị loại được kiểm bằng paper cụ thể bên dưới.

A có thời gian nhỏ hơn nhưng workload/validation khác và các lỗi mất nội dung đã được chứng minh ở những lượt trước. Không gọi C nhanh hơn A; cũng không dùng thời gian A để suy ra parser A chính xác hơn.

## 4. Những lỗi cũ đã hết trong ZIP mới

| Paper | Bằng chứng trong C |
| --- | --- |
| 2606.15794 | **415 elements**, trong đó 412 sentence; không còn cắt tại \endgroup như B chỉ có 6 elements. Vẫn partial, không vào handoff. |
| 2606.16683 | Không còn 20 sentence chứa \bibitem từ References; BibTeX vẫn 46 entry. |
| 2606.17009 | Không còn 55 sentence chứa \bibitem; BibTeX vẫn 54 entry. |
| 2606.17273 | Không còn 11 sentence chứa \bibitem; BibTeX vẫn 101 entry. |
| 2606.16709 | **6 list / 20 item**, đúng bản khôi phục sau lỗi options của \lstinline; không bị lùi thành 5/18. |
| 2606.17275 | Giữ **139 sentence, 3 formula, 21 BibTeX**, không quay lại preamble-only. |
| 2606.17014 | Giữ **1.092 sentence, 73 formula, 31 BibTeX**. |
| 2606.15739 | Giữ **25 formula**. |
| 2606.16732 | Source .TEX được parse, **400 elements, 31 BibTeX**. |
| 2606.16619 | Giữ kết quả math/\partial đã sửa, khớp local được kiểm. |

Không kết luận Harvmac của 2606.15794 đã được hiểu hoàn toàn: bài vẫn partial và BibTeX bằng 0. Lỗi cắt thân bài cụ thể đã hết.

## 5. Handoff và tồn đọng

- Handoff **1.384/1.667 publication = 83,02%** qua gate hiện tại. Có 1.306 paper có elements và 78 paper empty hợp lệ.
- **283 publication bị loại**, cùng tập ID với B; không phát sinh loại thêm hay nhận nhầm tập mới so B.
- Lý do ưu tiên trong manifest: 230 unresolved_citations, 42 partial_version, 10 gate_not_passed, 1 failed_version.
- Parquet handoff có **633.331 elements, 789.930 hierarchy edges, 54.732 BibTeX**.
- So từng dòng theo multiset với working JSONL của tập export-ready: tất cả ba bảng khớp, không thiếu/thừa.
- Những citation command engine nhận diện trong tập export-ready đều có key tương ứng trong unified BibTeX. Không suy ra mọi citation syntax/identity đã được kiểm độc lập.

Trạng thái version vẫn là **1.780 parsed, 342 partial, 1 failed, 91 empty_no_tex, 12 blocked_input**. Con số 100% trong parse_success_rate hiện vẫn mang nghĩa hoàn tất task publication, không phải mọi version đều parsed sạch.

**10.424 unresolved keys** vẫn ảnh hưởng **230 paper / 288 version**; **124 paper** có cite unresolved nhưng 0 BibTeX. Không cải thiện các số này so B và không quy tất cả cho parser, vì có input thiếu bibliography.

Paper failed **2606.15889** giữ nguyên như B: source main input file `paper/main_final_body_arxiv.inc` không có trong preparation. Không coi đây là regression mới ở C.

Ngoài partial/unresolved, ba formula output sai định dạng **đã tồn tại ở B** vẫn còn trong C và tập handoff: `2606.16251` có formula `$$$$`; `2606.16433` và `2606.17179` có formula kết thúc `\end{equation` thiếu dấu `}`. Các element này khớp byte với B/local, nên **không phải lỗi mới do lần chạy Colab**, nhưng chứng minh gate hiện tại chưa bảo đảm math normalization hoàn toàn đúng. Bằng chứng element ID/content được lưu trong JSON audit.

## 6. Benchmark Colab

C ghi nhận so B:

- Parse giảm **8,49%**: 353,441 → 323,448 s.
- Export giảm **3,25%**: 22,209 → 21,487 s.
- Parse + export giảm **8,18%**: 375,650 → 344,935 s, khoảng **5 phút 45 giây**.
- Peak parse RSS giảm **8,96%**: 735,992 → 670,027 MiB.
- Mean parse RSS giảm **9,86%**: 623,180 → 561,716 MiB.

Đây là so hai lượt Colab khác runtime. Các con số tốt hơn là kết quả quan sát, không chứng minh toàn bộ chênh lệch do tối ưu code.

Bằng chứng audit:

- **1.266 RAM samples**; tính lại peak **670,027 MiB**, mean **561,716201 MiB**, khớp số headline làm tròn.
- Elapsed cuối **323,4479 s**, khớp parse wall.
- Summary, receipt và benchmark cùng run ID `m2-20261112023010-a66a89ad`. Alias receipt/samples khớp file theo run ID.
- Runtime evidence ghi Colab, CPU count 2, 4 workers, google.colab import được, torch có nhưng không GPU, không nvidia-smi. Python 3.13.18; PyArrow 22.0.0; bibtexparser 1.4.4; psutil 5.9.5.
- Tổng file thực tế trong full.tar.gz sau giải nén **490.309.960 byte**, khớp summary; working/artifacts 401.977.068 + Parquet 88.332.892 = tổng.

Peak/mean RAM chỉ đo parse, không phải peak toàn hệ thống gồm export/backup. Total parse+export không bao gồm đóng tar/Drive backup và các bước notebook ngoài boundary.

Hạn chế provenance cũ vẫn còn: **git.revision = unknown**, dirty=false trong receipt không đủ xác nhận commit thực thi. Workspace hiện có commit b8f9093, nhưng không thay thế dữ liệu revision bị thiếu của runtime Colab. Việc toàn bộ JSONL khớp mốc local là bằng chứng nội dung bổ sung rất mạnh; không tự điền commit vào receipt cũ.

## 7. Kết luận

Chọn C làm bản output hiện tại. Các sửa đã kiểm được giữ nguyên trên Colab; không có regression mới trong full JSONL diff với bản local đã chấp nhận. C sửa các lỗi semantic B còn có và giữ các phần khôi phục so A. Hiệu năng lượt C không giảm so B; thời gian/RAM ghi nhận đều tốt hơn.

Không gọi đây là dữ liệu sạch 100%: 283 publication chưa qua gate và các partial/unresolved còn tồn tại. Hạn chế receipt chưa ghi revision là vấn đề báo cáo/provenance, không phải bằng chứng nội dung mới bị sai.

Bằng chứng máy đọc: `data/m2_comparison_20261111/latest/colab_latest_20261112_audit.json`. Không sửa code hoặc chạy lại benchmark Colab trong lượt đánh giá này; audit đọc các artifact đã chạy.
