# Khánh — Cleaning, labeling/gán nhãn và ví dụ cho poster

Cập nhật 01/12/2026 theo phiên **`20261130T134615Z-08eb9902`**. Đọc [nguồn và số liệu chung](README.md). Khánh phụ trách trọn phần nội dung **làm sạch, labeling/gán nhãn thủ công và tự động, định dạng nhãn, quy mô và ví dụ**. Danh chuẩn bị tổng quan/sản phẩm; phần nghiệp vụ nhãn và giải thích nhãn do Khánh tự viết, kiểm và trình bày.

## 1. Trình bày cleaning thực tế

- [ ] Đọc cleaner và dữ liệu của snapshot dùng trong phiên Drive; viết 2–3 câu mô tả bước thực sự áp dụng cho BibTeX và references: chuẩn hóa title, khóa tác giả, rút arXiv ID từ trường có dấu hiệu arXiv. Không liệt kê bước chưa chạy chỉ vì đề có nêu ví dụ.
- [ ] Chọn một entry thật, ghi `arxiv_id` bài trích dẫn + `citation_key`, làm bảng trước/sau cho 2–3 trường thay đổi đáng kể. Giữ bản gốc để truy lại; giải thích missing flags và ID xung đột nếu có. Dùng cùng ca với Nguyên khi phù hợp.

## 2. Giải thích quy trình gán nhãn

- [ ] Viết cách gán manual, bằng chứng đối chiếu và kiểm chéo: người gán xem gì, người kiểm xác nhận thế nào, xử lý bất đồng ra sao. Chỉ ghi tên người trực tiếp gán/kiểm khi có bằng chứng; không suy từ tên CSV sang đóng góp cá nhân.
- [ ] Tóm tắt cascade automatic thực tế: thứ tự rule, tín hiệu ID/title/author, xử lý ca thiếu bằng chứng và quyết định NO_MATCH. `run_manifest.json` ghi `rule_version=khanh-cascade-m3-v3`; ghi rõ các quyết định cũ được giữ lại nếu mô tả release v3. Ngưỡng cụ thể phải đối chiếu code/rule freeze của phiên, không lấy từ bản khác.
- [ ] Kiểm tình trạng review của release. Manifest model ghi **historical replay**; staging READY không tự chứng minh mọi nhãn đã được người kiểm độc lập. Manifest automatic v3 trong repo còn ghi REVIEW_REQUIRED: giải thích đúng phạm vi đã audit, số mẫu/cách chọn và phần chưa kiểm, không gọi toàn bộ 90.000 nhãn là nhãn đã kiểm tay.

## 3. Định dạng nhãn bắt buộc phải thấy trên poster

Đề yêu cầu trình bày định dạng nhãn cả trên poster và repo; chỉ ghi “có manual và automatic” là chưa đủ.

- [ ] Làm bảng hoặc sơ đồ hai trường hợp trong cùng publication: **MATCH** có một candidate đúng nhận 1, còn lại 0; **NO_MATCH** có cả hàng candidate bằng 0. PENDING/chưa nhãn không tham gia train/metric; không tự chuyển thành negative.
- [ ] Trình bày một dòng nhãn thực tế, dùng key `(arxiv_id, citation_key)` và các trường `status`, `groundtruth_arxiv_id`, `label_source`. Chú thích ngắn `evidence`, `annotator`, `reviewer`, `rule_version` để truy nguồn. Ground truth rỗng phải đọc cùng status.
- [ ] Phân biệt entry có nhãn với số cặp entry–candidate và số dòng predictions. Trao đổi Khang để giữ cùng quy ước NO_MATCH/MRR@5, không nhận phần đánh giá model thay Khang.

## 4. Chuẩn bị bảng quy mô và đối chiếu yêu cầu

Nguồn: labels local giải nén có SHA-256 **khớp phiên Drive**, xem [README](README.md#số-liệu-thống-nhất).

| Pool | Bài | Entries | MATCH | NO_MATCH |
|---|---:|---:|---:|---:|
| Manual | 20 | 400 | 198 | 202 |
| Automatic | 1.998 | 90.000 | 35.159 | 54.841 |
| Tổng | 2.018 | 90.400 | 35.357 | 55.043 |

- [ ] Viết caption: nhóm 4 người cần ≥20 bài manual, ≥400 entries, mỗi bài ≥20 labeled entries. Bộ này có đúng 20 entry/bài manual; sàn đề là số entry được gán, không phải số MATCH. Automatic đạt `1.998/(20.000−20)=10%`, cũng vượt sàn 8 bài.
- [ ] Đối chiếu mọi BibTeX entry của từng bài automatic đã có nhãn; đếm PENDING/thiếu key/duplicate bằng nguồn cùng snapshot. Không suy “label hết mọi entry” chỉ từ tổng 90.000 hay PENDING=0. Kiểm manual/automatic không giao nhau.
- [ ] Nếu đưa audit lên poster, ghi cỡ mẫu, cách chọn, người review và kết quả thật; không dùng tên trạng thái READY thay thống kê chất lượng nhãn.

## 5. Chọn ví dụ và hoàn thiện nội dung

- [ ] Chọn một **MATCH đã xác minh**: BibTeX gốc → dấu hiệu đối chiếu → reference có arXiv ID đúng. Ghi bài trích dẫn, key, nguồn nhãn, trường bằng chứng và vị trí dòng trong labels đúng hash. Gửi ca này cho Nguyên tính 7 feature của candidate đúng và một candidate sai.
- [ ] Chọn một **NO_MATCH đã xác minh**, giải thích vì sao không có reference tương ứng trong candidate pool cùng bài. Không dùng một ca chỉ thiếu metadata làm bằng chứng chắc chắn NO_MATCH.
- [ ] Chuẩn bị đoạn cleaning, bảng trước/sau, sơ đồ nhãn, bảng quy mô, ca MATCH/NO_MATCH và caption/nguồn; chọn bản rút gọn vừa poster, giữ phần chi tiết làm ghi chú.
- [ ] Chuẩn bị lời trình bày 1–2 phút: cleaning khác labeling thế nào, nhãn auto khác manual thế nào, một entry có bao nhiêu positive và vì sao có NO_MATCH. Tự đưa phần này vào poster chung và kiểm bản cuối.

Căn cứ: [đề M3 — Data Labelling](../../ARXIV_PROJECT_FULL.md#data-labelling), [hợp đồng](../milestone3/HOP_DONG_DU_LIEU_M3.md), [tài liệu cleaning/labelling](../milestone3/KHANH_CLEANING_LABELLING.md), [manifest automatic v3](../../data-M3/handoff/khanh-20261121/automatic-v3-final-manifest.json). Các checkbox là phần cần chuẩn bị/xác nhận, chưa phải đã nghiệm thu.
