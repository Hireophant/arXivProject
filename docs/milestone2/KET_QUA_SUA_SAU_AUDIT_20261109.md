# Kết quả sửa M2 sau audit ngày 09/11/2026

Bản sửa nối tiếp `6f9c948` trên nhánh `fix/m2-parser-quality-pilot`. Phạm vi kiểm thử gồm **484 test code** và **20 bài thật với 27 version** từ snapshot Danh. Cả 20 bài ghi và đọc lại được working output. **11 bài đạt gate**, với 15 version `parsed`, 10 `partial` và 2 `failed`. Mẫu gồm bài từng lỗi và bài đã qua dùng để kiểm hồi quy. Bản này chưa được chạy lại trên toàn bộ 1.667 bài.

| Nhóm audit | Cách xử lý |
| --- | --- |
| Compilation path | Đọc include bằng lexer, bảo vệ verbatim, listing và thân khai báo macro. Tuân theo `\includeonly`. Mang flag tường minh qua `\input` literal theo thứ tự. Nhánh phụ thuộc engine hoặc macro thực thi chưa chứng minh vẫn có diagnostic. |
| Toán và dedup | Giữ `math` và `\ensuremath` trong câu rồi chuẩn hóa về `$...$`. Giữ hai cột và từng hàng của `numcases` trong cấu trúc `cases`, báo riêng các ca cần ngữ cảnh đánh số hàng. Mở rộng macro toán khi có thể thay bằng token hoặc nhóm đã được chứng minh an toàn. Hai version có giá trị toán khác nhau trong ca hồi quy giữ hai element. |
| Grammar và hierarchy | Thêm counter/TOC, số La Mã literal, phần hiển thị của `\twocolumn`, landscape, listing-only box và một số figure, metadata, lệnh tham chiếu. Giữ caption, title và thứ tự item khi gỡ wrapper có bằng chứng. D3 vẫn kiểm nội dung cha–con. |
| Bibliography và citation | Báo rõ từng file thiếu dù các file khác có entry. Đọc AMSRefs và giữ author theo thứ tự. Đọc năm xuất bản sau tiêu đề trích dẫn. Recovery theo đúng `.bbl` được gọi tường minh, dùng `.bbl` root làm fallback khi thiếu `.bib` và ghi rõ mức phục hồi. |
| Identity và chi phí | Giữ C3 và đối chiếu theo version. Tái dùng bảng map citation đã chuẩn hóa, cache chuẩn hóa title/author và tra diagnostic theo khóa. Ca `2606.16653` nhiều cặp identity hoàn tất phần parse mẫu trong khoảng 5,6 giây trên máy kiểm. Đây là số đo local của một ca, không phải benchmark Colab. |
| M1, root và source thiếu | Giữ raw `.tex/.bib` và receipt cũ. Tải đúng version khi cần, xác minh archive và fingerprint trước khi dùng. Root mơ hồ hoặc source cũ đã bị M1 chặn vẫn cần bằng chứng phù hợp. |

Các bài `2606.15747` và `2606.15754` qua gate sau khi sửa grammar. Hai version `2606.16263` qua sau khi bổ sung AMSRefs. Hai version Harvmac của `2606.15794` vẫn qua. Các ca đã sửa list, comment bibliography, metadata AMS và D3 của lượt trước đều giữ được kết quả trong mẫu.

Archive `2606.15889v1` tải được và khớp fingerprint, cung cấp `paper/main_final_body_arxiv.inc`. Bài đọc được thân tài liệu, từ `failed` chuyển sang `partial` vì còn macro và identity. Bundle mới có 27 version, 26 artifact bibliography và 11 dependency. Lượt tải dừng khi arXiv trả 429 ở `2606.16410v1`. Bốn MiB đã tải của version này vẫn ở cache để có thể nối tiếp.

Các lỗi còn lại trong mẫu gồm bibliography và conditional chưa giải được ở `2606.15755`, grammar box/protocol ở `2606.15822`, identity ở `2606.15893` và `2606.15945`, cờ compile ngoài source của `2606.15991v2`, thiếu `aas_macros.sty` ở `2606.16297`, root chưa có bằng chứng của `2606.16410`, và nhóm lỗi cite/identity/grammar ở `2606.16653`. Các ca thiếu file hoặc mơ hồ giữ diagnostic để tránh bàn giao nội dung đoán.

Trên Colab, đặt `PAPERS_THIS_RUN` theo số bài muốn chạy mỗi lượt và dùng [hướng dẫn recovery](HUONG_DAN_RECOVERY_BIBLIOGRAPHY.md) nếu cần gói archive xác minh. Bundle và log local nằm dưới `data/m2_remaining_20261108/post_push_audit/`. Các dữ liệu này được giữ ngoài Git.
