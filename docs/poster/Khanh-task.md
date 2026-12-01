# Khánh — Cleaning, labeling/gán nhãn và ví dụ cho poster

Cập nhật 01/12/2026 theo gói cuối **`m3_submission_rebuild_20261130`**. Đọc [nguồn và số liệu chung](README.md). Khánh phụ trách trọn phần nội dung **làm sạch, labeling/gán nhãn thủ công và tự động, định dạng nhãn, quy mô và ví dụ**. Danh chuẩn bị tổng quan/sản phẩm; phần nghiệp vụ nhãn và giải thích nhãn do Khánh tự viết, kiểm và trình bày.

## 1. Trình bày cleaning thực tế

- [ ] Đọc cleaner và dữ liệu của snapshot của gói cuối; viết 2–3 câu mô tả bước thực sự áp dụng cho BibTeX và references: chuẩn hóa title, khóa tác giả, rút arXiv ID từ trường có dấu hiệu arXiv. Không liệt kê bước chưa chạy chỉ vì đề có nêu ví dụ.
- [ ] Chọn một entry thật, ghi `arxiv_id` bài trích dẫn + `citation_key`, làm bảng trước/sau cho 2–3 trường thay đổi đáng kể. Giữ bản gốc để truy lại; giải thích missing flags và ID xung đột nếu có. Dùng cùng ca với Nguyên khi phù hợp.

## 2. Giải thích quy trình gán nhãn

- [ ] Viết cách gán manual, bằng chứng đối chiếu và kiểm chéo: người gán xem gì, người kiểm xác nhận thế nào, xử lý bất đồng ra sao. Chỉ ghi tên người trực tiếp gán/kiểm khi có bằng chứng; không suy từ tên CSV sang đóng góp cá nhân.
- [ ] Tóm tắt cascade của nhãn automatic và bằng chứng xác minh các mục được rà lại khi dựng gói cuối. Đối chiếu phiên bản rule và ngưỡng với artifact của từng lần chạy. Gói cuối giữ 90.000 nhãn automatic, trong đó một nhãn train đổi sang MATCH sau khi URL được xác minh từ source.
- [ ] Mô tả phạm vi kiểm nhãn. READY xác nhận gói qua validator, còn nhận định về kiểm thủ công cần dựa trên số mục, cách chọn mẫu và provenance. [Nguồn gói cuối](../milestone3/KICH_BAN_HOP_TEAM_20261201.md#5-m3--split-mới-cách-chọn-model-và-kết-quả-theo-mẫu-số).

## 3. Định dạng nhãn bắt buộc phải thấy trên poster

Đề yêu cầu trình bày định dạng nhãn cả trên poster và repo; chỉ ghi “có manual và automatic” là chưa đủ.

- [ ] Làm bảng hoặc sơ đồ hai trường hợp trong cùng publication: **MATCH** có một candidate đúng nhận 1, còn lại 0; **NO_MATCH** có cả hàng candidate bằng 0. PENDING/chưa nhãn không tham gia train/metric; không tự chuyển thành negative.
- [ ] Trình bày một dòng nhãn thực tế, dùng key `(arxiv_id, citation_key)` và các trường `status`, `groundtruth_arxiv_id`, `label_source`. Chú thích ngắn `evidence`, `annotator`, `reviewer`, `rule_version` để truy nguồn. Ground truth rỗng phải đọc cùng status.
- [ ] Phân biệt entry có nhãn với số cặp entry–candidate và số dòng predictions. Trao đổi Khang để giữ cùng quy ước NO_MATCH/MRR@5, không nhận phần đánh giá model thay Khang.

## 4. Chuẩn bị bảng quy mô và đối chiếu yêu cầu

Nguồn dữ liệu: [Tổng hợp nhãn và split của gói cuối](../milestone3/KICH_BAN_HOP_TEAM_20261201.md#5-m3--split-mới-cách-chọn-model-và-kết-quả-theo-mẫu-số).

| Pool | Bài | Mục có nhãn | MATCH | NO_MATCH |
|---|---:|---:|---:|---:|
| Manual v2 | 20 | 1.299 | 858 | 441 |
| Automatic | 1.998 | 90.000 | 35.394 | 54.606 |
| Tổng | 2.018 | 91.299 | 36.252 | 55.047 |

- [ ] Viết caption về 20 bài gán tay và 1.998 bài gán tự động. Trong gói cuối, cả 20 bài manual có ít nhất 20 MATCH, thấp nhất là 26. Automatic phủ 1.998/19.980 = 10% số bài ngoài nhóm manual.
- [ ] Đối chiếu coverage, PENDING, key thiếu và trùng bằng nguồn cùng snapshot. Nếu trình bày kết quả audit, ghi cỡ mẫu, cách chọn và nguồn bằng chứng.

## 5. Chọn ví dụ và hoàn thiện nội dung

- [ ] Chọn một **MATCH đã xác minh**: BibTeX gốc → dấu hiệu đối chiếu → reference có arXiv ID đúng. Ghi bài trích dẫn, key, nguồn nhãn, trường bằng chứng và vị trí dòng trong labels đúng hash. Có thể nối với ca graphene `2602.03378 / CaNeGui09` trong [bảng feature của Nguyên](Nguyen-task.md). Khi mô tả nguồn nhãn của ca này, dùng đúng provenance trong gói cuối.
- [ ] Chọn một **NO_MATCH đã xác minh**, giải thích vì sao không có reference tương ứng trong candidate pool cùng bài. Không dùng một ca chỉ thiếu metadata làm bằng chứng chắc chắn NO_MATCH.
- [ ] Chuẩn bị đoạn cleaning, bảng trước/sau, sơ đồ nhãn, bảng quy mô, ca MATCH/NO_MATCH và caption/nguồn; chọn bản rút gọn vừa poster, giữ phần chi tiết làm ghi chú.
- [ ] Chuẩn bị lời trình bày 1–2 phút: cleaning khác labeling thế nào, nhãn auto khác manual thế nào, một entry có bao nhiêu positive và vì sao có NO_MATCH. Tự đưa phần này vào poster chung và kiểm bản cuối.

Căn cứ: [đề M3 — Data Labelling](../../ARXIV_PROJECT_FULL.md#data-labelling), [hợp đồng](../milestone3/HOP_DONG_DU_LIEU_M3.md), [tài liệu cleaning/labelling](../milestone3/KHANH_CLEANING_LABELLING.md), [manifest automatic v3](../../data-M3/handoff/khanh-20261121/automatic-v3-final-manifest.json). Các checkbox là phần cần chuẩn bị/xác nhận, chưa phải đã nghiệm thu.
