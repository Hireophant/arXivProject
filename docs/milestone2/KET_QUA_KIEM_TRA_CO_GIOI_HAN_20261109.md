# Sửa M2 và kiểm tra trên 10 bài gốc ngày 09/11/2026

Bản sửa nối tiếp `ca7edab` trên nhánh `fix/m2-parser-quality-pilot`. Nhánh vẫn chứa các commit của nhóm đến `05ed4cc`, gồm resolver cho import/subfile, danh sách và reference có bằng chứng. M1 và preparation tiếp tục giữ whitelist `.tex/.bib`, tên logic và fingerprint của snapshot. Các trường hợp M1 đã sửa như `con.tex`, `aux.tex` và tên chỉ khác hoa/thường dùng lại resolver hiện có.

| Nhóm | Phần đã sửa trong M2 |
| --- | --- |
| Công thức | Nhận macro có biên toán trước khi tách câu. Chuẩn hóa inline thành `$...$` và block thành `equation`. Giữ hàng và cột trong `align` và `eqnarray`. |
| Macro và environment | Đọc đối số mặc định, thay đổi định nghĩa theo thứ tự nguồn, `\let` và phạm vi environment cho macro inline có thể chứng minh. Phân biệt khai báo với lần gọi và giữ tiêu đề của các box định dạng đã hỗ trợ. |
| D3 và element rỗng | Dựng lại nội dung cha từ con theo thứ tự. Giữ nhãn `\item[...]`, URL có `%20`, nội dung dưới heading trong list và lệnh vẽ TikZ. Bỏ node chỉ có định dạng sau khi chứng minh nội dung rỗng. |
| Root và include | Dùng metadata có provenance để phân biệt root. Chỉ dùng tiêu đề M1 cho version mới nhất và giữ lỗi khi còn nhiều ứng viên. Phân biệt include thân bài với tệp vẽ. Đọc Plain TeX Harvmac với đúng revision đã xác minh. |
| Bibliography | Lấy `.bbl` và dependency tường minh từ archive khớp version và checksum. Phục hồi opener BibTeX bị lặp, giữ raw và vị trí. Bỏ comment khỏi trường bibliographic để tránh tác giả hoặc năm giả. |
| Identity | Đọc DOI, URL và arXiv ID tường minh. Giữ cú pháp toán trong tiêu đề, chuẩn hóa cách ghi tên và dùng số báo cáo Harvmac khi toàn bộ entry cùng key giống từng byte. Xung đột chưa đủ chứng cứ vẫn cần review. |
| Gate | Giữ kiểm tra cấu trúc, citation và identity. Báo riêng bài có working output, trạng thái từng version và bài đạt điều kiện bàn giao. |

Suite code qua **472/472**. Kiểm riêng **10 publication, 12 version** từ dữ liệu gốc. Cả 10 working output ghi và đọc lại thành công. Có **10 version `parsed`, 1 `partial`, 1 `failed`** và **8 publication đạt gate**. Mẫu này được chọn để tái hiện lỗi, nên tỷ lệ trên mẫu không đại diện cho 1.667 bài.

| Bài gốc | Kết quả kiểm riêng |
| --- | --- |
| `2606.15794` | Hai version Harvmac đạt gate với công thức, footnote và reference. |
| `2606.15979`, `2606.16963` | Đạt gate sau khi sửa nhãn danh sách và xử lý TikZ đúng ngữ cảnh. |
| `2606.16571`, `2606.16619` | Đạt gate sau khi sửa comment trong bibliography và lệnh `\providecommand` của metadata AMS. |
| `2606.16475` | Đạt gate khi dùng archive xác minh để chọn `main.tex`, đồng thời đọc đúng khoảng lề và ký hiệu `£`. |
| `2606.16795`, `2606.17174` | Đạt gate sau khi xử lý conditional ký tự và dựng lại nội dung danh sách. |
| `2606.15889` | Thiếu `paper/main_final_body_arxiv.inc`, là thân bài chứ không phải tệp hình. Cần archive đúng version để khôi phục. |
| `2606.15945` | Đã lấy `.bbl` đúng version. Vẫn còn `\IfFileExists` chưa giải được và hai entry “Branch groups” có khác biệt tên tác giả, cần xác minh trước khi gộp. |

Lượt toàn corpus đã hoàn tất trước yêu cầu giới hạn kiểm thử ghi nhận 678 bài đạt gate và 1.665 bài qua kiểm tra storage trên 1.667 bài. Số đó thuộc snapshot code `0020a56cde52`. Bản sửa sau cùng `c8a42610caf0` được xác minh trên mẫu 10 bài nêu trên. Kết quả bàn giao của bản cuối trên toàn corpus chưa được đo.

Gói recovery local `data/m2_remaining_20261108/dependency-bundle-visit1/manifest.json` chứa 26 version đã xác minh. Lượt tải bổ sung lấy được ba archive rồi dừng khi arXiv trả HTTP 429. Các version thiếu source hoặc trả 404, reference mơ hồ và macro phụ thuộc thực thi TeX vẫn cần dữ liệu gốc, review hoặc bộ đọc bổ sung. Parser M2 đọc local. Bước tải archive recovery là lệnh riêng.
