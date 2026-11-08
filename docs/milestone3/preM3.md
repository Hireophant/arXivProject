# preM3 — Tìm hiểu Milestone 3 Ngày cập nhật: **08/11/2026**.

**Mục tiêu trong 2 ngày:** mỗi người tìm hiểu chi tiết phần mình phụ trách, chọn **một/hai cách làm đơn giản để đề xuất** và chuẩn bị **một ví dụ nhỏ** để giải thích cho nhóm. Sau buổi họp, nhóm mới chốt hướng và chia việc triển khai.

Nguồn yêu cầu: [Đề bài M3 trong repo](../../ARXIV_PROJECT_FULL.md#milestone-matching). Khối lượng 2 ngày dưới đây là cách tổ chức của nhóm; các yêu cầu hoàn thành M3 trong đề vẫn giữ nguyên.

## 1. Phân công và mức độ cần đạt

| Người           | Phần tìm hiểu                | Hiểu đơn giản                                            |
| ----------------- | ------------------------------- | ------------------------------------------------------------ |
| **Khánh**  | **Cleaning + Labelling**  | Làm sạch thông tin và xác định đáp án đúng       |
| **Nguyên** | **Feature Engineering**   | Tạo các dấu hiệu để so sánh entry với reference      |
| **Khang**   | **Modeling + Evaluation** | Tìm hiểu model học, xếp hạng và tính điểm thế nào |

**Lead:** nhận kết quả, tổng hợp và chốt hướng cùng nhóm; không nhận riêng một phần nghiên cứu kỹ thuật trong đợt này.

**Phần cần tìm hiểu được giữ chi tiết để định hướng đọc; phần mang tới buổi họp được rút gọn.** Mỗi người dùng các câu hỏi bên dưới để hiểu vấn đề, ghi lại chỗ chưa rõ và đề xuất cách bắt đầu. Báo cáo chỉ cần chọn lọc những ý chính, không phải viết thành tài liệu dài cho từng câu hỏi.

Đợt này chưa yêu cầu viết code hoàn chỉnh, train model thật, benchmark tốc độ/RAM hoặc chứng minh phương án tối ưu. Có thể tìm hiểu các hướng và đánh đổi qua tài liệu; việc thử nghiệm, đo đạc sẽ làm sau khi nhóm chọn hướng.

## 2. Cả ba cần hiểu chung những gì?

- **Publication:** một bài báo nhóm đang xử lý.
- **BibTeX entry:** một mục tài liệu tham khảo lấy từ source LaTeX ở M2.
- **Candidate reference:** một reference có arXiv ID, crawl từ Semantic Scholar ở M1, được đem ra so với entry.
- **Ground truth:** đáp án đúng đã gán nhãn.
- **Feature:** dấu hiệu so sánh, ví dụ độ giống tên bài.

Với bài P, ghép entries của P với references của **chính P**. Mỗi entry có tối đa một match đúng, hoặc không có match trong danh sách. Ví dụ P có 3 entries và 4 references thì có 12 cặp để xem xét, không phải mỗi entry có 4 đáp án đúng.

**Mẫu dùng chung:** chọn một bài từ M1–M2, lấy khoảng **3–5 entries và vài candidates** để minh họa. Nếu dữ liệu thật chưa sẵn sàng, dùng mẫu tự tạo và ghi rõ. Mẫu nhỏ này phục vụ tìm hiểu, không tính là đã đáp ứng số lượng gán nhãn của đề.

## 3. Khánh — Cleaning + Labelling

### Cần tìm hiểu

| Nội dung                                | Những câu hỏi cần tìm hiểu                                                                                                                                                                                                                  |
| ---------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Kiểm kê dữ liệu đầu vào** | `bibtex` M2 và `references` M1 có những trường nào? Trường nào thường thiếu hoặc khác cách viết? Nối hai phía theo `arxiv_id` và xác định entry bằng `citation_key` ra sao?                                        |
| **Làm sạch title**               | Xử lý chữ hoa/thường, khoảng trắng, dấu câu, dấu ngoặc hoặc lệnh LaTeX thế nào? Có nên bỏ mọi dấu câu hoặc từ phổ biến không? Khi nào việc làm sạch quá mạnh khiến hai tài liệu khác nhau trông giống nhau? |
| **Chuẩn hóa tác giả**          | Tên đầy đủ và tên viết tắt, tên có dấu, thứ tự họ tên hoặc danh sách tác giả khác thứ tự được xử lý thế nào? Làm sao tránh coi hai người trùng họ là cùng tác giả?                                        |
| **Xử lý trường thiếu**        | Entry thiếu title hoặc authors thì còn dựa vào thông tin gì? Khi nào cần xem lại source hoặc nguồn khác để xác minh?                                                                                                             |
| **Gán nhãn thủ công**          | Người gán nhãn cần xem title, tác giả và thông tin nào khác? Khi nào kết luận match, no-match hoặc cần kiểm tra thêm? Nên ghi lại bằng chứng gì để người khác hiểu quyết định?                                    |
| **Gán nhãn tự động**          | So khớp arXiv ID, regex hoặc độ giống title kết hợp tác giả có thể dùng ra sao? Nếu hai candidates đều gần giống thì chọn thế nào? Bộ matcher đơn giản có thể nhầm ở đâu?                                          |
| **Lưu nhãn**                     | Lưu bài nào, entry nào, reference đúng nào và nhãn do người hay máy tạo ra sao? Phân biệt no-match đã xác nhận với entry chưa kiểm tra bằng cách nào?                                                                    |
| **Kiểm tra chất lượng**        | Có thể kiểm lại một mẫu nhãn tự động bằng tay ra sao? Những lỗi nào cần thống kê? Cách làm đề xuất tiết kiệm công sức ở đâu và đổi lại rủi ro gì?                                                              |

Tìm hiểu cả cách làm tay và cách tự động để thấy đánh đổi giữa độ tin cậy, tốc độ và công sức. Chọn một hướng tự động đơn giản để giải thích trong buổi họp; kế hoạch kiểm tra chất lượng có thể trình bày bằng lời, chưa cần chạy trên toàn corpus.

**Điểm cần hiểu đúng:** nhãn chưa rõ không được tự coi thành no-match. Theo đề, matcher tự động phải gán mọi entry của publication được chọn; nếu thiết kế có bước chuyển ca khó sang review thì cần nghĩ cách hoàn tất các ca đó khi triển khai.

### Tới buổi họp cần có

- [ ] Mô tả ngắn 2–3 bước cleaning cơ bản và lý do dùng.
- [ ] Một số cách gán nhãn tự động dự kiến, giải thích bằng lời hoặc các bước đơn giản.
- [ ] Một ví dụ: entry ban đầu → làm sạch → chọn reference → ghi đáp án.
- [ ] Nêu 1–2 chỗ dễ nhầm, ví dụ title giống nhưng tác giả khác.

**Câu hỏi cần trả lời được:** Với một entry cụ thể, bạn dựa vào đâu để chọn reference đúng?

## 4. Nguyên — Feature Engineering

### Cần tìm hiểu

| Nội dung                         | Những câu hỏi cần tìm hiểu                                                                                                                                                                                            |
| --------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Vai trò của feature**   | Feature giúp model phân biệt cặp đúng/sai thế nào? Model nhận từng cặp entry–reference hay danh sách candidates, và dạng đầu vào đó ảnh hưởng feature ra sao? Trao đổi ý tưởng này với Khang. |
| **Độ giống title**       | Có thể so chuỗi hoặc so tập từ bằng những cách nào? Chọn một cách đơn giản để hiểu công thức và tính tay. Cách đó xử lý thiếu từ, viết tắt hoặc đổi thứ tự từ ra sao?                 |
| **Độ trùng tác giả**   | So sánh danh sách tác giả thế nào khi tên viết tắt, khác thứ tự hoặc thiếu tác giả? Có chung một họ đã đủ để kết luận chưa?                                                                     |
| **Thông tin định danh**  | Nếu entry chứa arXiv ID, DOI hoặc URL thì tận dụng thế nào? Phía candidate có thông tin tương ứng để đối chiếu không?                                                                                   |
| **Dữ liệu thiếu**        | Thiếu title hoặc authors thì biểu diễn feature ra sao? Làm sao phân biệt thiếu thông tin với hai giá trị thực sự không giống nhau?                                                                         |
| **Feature dễ gây nhầm**  | Vì sao title rất giống vẫn có thể là hai bài khác nhau? Feature tác giả hoặc định danh có thể bổ sung thông tin thế nào? Chuẩn bị ví dụ có cặp đúng và cặp sai.                               |
| **Thông tin hierarchy M2** | Đề cho phép dùng hierarchy: thông tin ngữ cảnh nào có thể hữu ích, có nối được về citation key không và việc dùng nó có phức tạp không? Chỉ cần nêu khả năng, chưa cần triển khai.       |
| **Chi phí tính toán**    | Feature nào có vẻ đơn giản, feature nào cần nhiều xử lý? Phần nào có thể tính một lần cho entry/reference rồi dùng lại cho nhiều cặp? Cần đo gì sau này để kiểm tra tốc độ và RAM?        |
| **Kiểm chứng lợi ích**  | Có thể phối hợp Khang so sánh kết quả trên validation khi thêm/bớt một feature ra sao? Vì sao thêm nhiều feature chưa chắc làm kết quả tốt hơn?                                                        |

Từ phần tìm hiểu, chọn **2–3 features cơ bản** để đề xuất ban đầu. Với mỗi feature cần hiểu cách tính, ý nghĩa, thông tin đầu vào và một hạn chế. Ví dụ cách đo title đơn giản: số từ chung chia cho số từ khác nhau trong cả hai title.

### Tới buổi họp cần có

- [ ] Một bảng gồm những features: tên, cách tính hoặc mô tả và ý nghĩa.
- [ ] Một ví dụ tính tay trên một cặp đúng và một cặp sai.
- [ ] Giải thích vì sao nên dùng các features đó để bắt đầu.
- [ ] Mô tả ngắn đầu ra cho Khang, ví dụ: một cặp có độ giống title 0,8 và có chung tác giả.

Chỉ dùng những trường thực có ở hai phía; không mặc định `references` có DOI, journal hoặc publication year. Ngày submission arXiv cũng không mặc nhiên là năm xuất bản trong BibTeX. Các hướng nâng cao như embeddings chỉ cần ghi lại nếu gặp trong tài liệu, không thuộc phần phải làm demo trong 2 ngày.

**Câu hỏi cần trả lời được:** Từ hai tên bài và danh sách tác giả, bạn tạo ra những con số nào để model so sánh?

## 5. Khang — Modeling + Evaluation

### Cần tìm hiểu

| Nội dung                                  | Những câu hỏi cần tìm hiểu                                                                                                                                                                                                            |
| ------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Cách biểu diễn bài toán**     | Phân loại từng cặp entry–reference và xếp hạng một danh sách candidates khác nhau ở đâu? Mỗi cách nhận input, nhãn và trả output gì? Chọn một hướng model cơ bản để tìm hiểu kỹ hơn và đề xuất.        |
| **Tổ chức dữ liệu train**        | Ghép publication, citation key, candidate ID, features và nhãn thế nào? Cặp đúng mang nhãn 1, cặp sai mang nhãn 0 ra sao? Cần nhận những dữ liệu nào từ Khánh và Nguyên?                                               |
| **Nhiều cặp sai, ít cặp đúng** | Một entry có tối đa một match nhưng nhiều candidates sai thì việc học có thể gặp vấn đề gì? Có những hướng xử lý cơ bản nào? Ghi nhận vấn đề để triển khai sau, chưa cần thử nghiệm giải quyết ngay. |
| **No-match và chưa gán nhãn**    | Entry đã xác nhận no-match có hàng toàn negative; entry chưa gán nhãn khác nó ở đâu? Hai trường hợp được đưa vào dữ liệu train và đánh giá thế nào?                                                         |
| **Cho điểm và lấy top 5**        | Model chấm điểm từng candidate, sắp giảm dần và lấy 5 đầu ra sao? Nếu có ít hơn 5 candidates thì xử lý thế nào? Candidates phải cùng publication và không lặp ID trong danh sách.                                 |
| **Chia train/valid/test**            | Vai trò của từng tập là gì? Vì sao phải chia theo publication, giữ các versions cùng bài trong cùng tập? Số publications mỗi tập theo đề cho nhóm 4 người là bao nhiêu?                                             |
| **Chọn cấu hình**                 | Validation giúp chọn model, feature hoặc ngưỡng thế nào? Vì sao không dùng đáp án test để sửa cách làm? Các bước học tham số từ dữ liệu cần fit trên train như thế nào?                                      |
| **MRR@5**                            | Reference đúng ở hạng 1–5 nhận bao nhiêu điểm? Ngoài top 5 hoặc no-match thì sao? Mẫu số gồm những entries nào? Vì sao không lấy trung bình đơn giản điểm từng bài khi số entries khác nhau?                  |
| **So với cách đơn giản**        | Có thể dùng matcher của Khánh làm baseline ra sao? Muốn so công bằng thì cần dùng cùng candidates và split thế nào? Nhãn automatic có thể sai thì nên đọc kết quả đánh giá với lưu ý gì?                    |
| **Kết quả đầu ra**               | Bảng `predictions` cần những cột nào? Ground truth khác danh sách model dự đoán thế nào? Thử đọc một dòng gồm publication, citation key, partition, đáp án và 5 candidates.                                         |

Tìm hiểu sự khác nhau giữa các hướng để có lý do chọn, rồi tập trung đề xuất **một hướng cơ bản**. Có thể nêu ưu/nhược điểm dự kiến qua tài liệu; đợt này không phải train nhiều model hoặc chứng minh model nào tốt nhất. Nếu gặp hướng dùng LLM hoặc pretrained model, ghi nhớ đề quy định đánh giá tách khỏi nhóm dùng phương pháp khác.

### Tới buổi họp cần có

- [ ] Giới thiệu ngắn những hướng model cơ bản và dữ liệu nó cần (so sánh những hướng đó).
- [ ] Luồng dễ hiểu: features + nhãn → train → cho điểm candidates → lấy top 5.
- [ ] Một ví dụ xếp hạng và tự tính MRR@5.
- [ ] Giải thích cách chia train/valid/test theo publication và cần nhận gì từ Khánh, Nguyên.

Có thể dùng điểm model giả định để minh họa xếp hạng, nhưng phải ghi rõ đó là điểm minh họa, không phải kết quả đã train. Cần hiểu các vấn đề như tuning, mất cân bằng và so sánh baseline ở mức ý tưởng; việc code và đo kết quả để giai đoạn triển khai.

**Ví dụ tự tính:** ba entries có đáp án đúng ở hạng 1, hạng 2 và ngoài top 5 thì `MRR@5 = (1 + 0,5 + 0) / 3 = 0,5`. Theo cách tính đề mô tả, entry no-match không có reference đúng trong top 5 nên đóng góp 0.

**Câu hỏi cần trả lời được:** Model xếp reference đúng ở hạng 2 thì được bao nhiêu điểm, và tính điểm chung thế nào?

## 6. Mỗi người mang gì tới buổi họp?

Chuẩn bị **khoảng 1 trang ghi chú**, trao đổi trong **khoảng 5 phút**, gồm:

1. Phần mình phụ trách là gì và dùng để làm gì?
2. Một cách làm đơn giản đề xuất, giải thích các bước.
3. Một ví dụ chạy tay trên mẫu chung.
4. Đầu vào cần gì, đầu ra đưa cho ai?
5. Một điểm chưa rõ hoặc dễ sai, kèm 1–2 nguồn đã đọc để nhóm xem lại.

## 7. Ghi nhớ yêu cầu M3 cuối cùng — thực hiện ở giai đoạn sau

Bảng này để biết đích đến; **không phải khối lượng phải hoàn thành trong 2 ngày**. Nhóm có 4 thành viên nên số lượng theo đề vẫn tính cho 4 người.

| Nội dung             | Yêu cầu cuối cùng                                                                                                                                 |
| --------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------- |
| Gán nhãn tay        | Ít nhất **20 publications**, mỗi bài ít nhất **20 labeled entries**, tổng ít nhất **400 entries**                          |
| Gán nhãn tự động | Ít nhất **10% số publications ngoài manual pool**, đồng thời ít nhất **8 publications**; gán mọi entry của bài được chọn |
| Validation            | **4 bài manual + 4 bài automatic**                                                                                                            |
| Test                  | **4 bài manual + 4 bài automatic**                                                                                                            |
| Train                 | Các publications còn lại trong hai pool đã gán nhãn                                                                                            |
| Evaluation            | Top 5 candidates và **MRR@5** trên labeled entries trong test                                                                                 |
| Nộp cuối            | Dataset Hugging Face đủ 6 bảng Parquet, repo code public và poster một trang A2 dọc dạng `.pptx`                                             |

Các schema chi tiết, xuất bảng `predictions`, hoàn thiện nhãn toàn nhóm, huấn luyện, kiểm thử và tối ưu sẽ được phân công khi triển khai. Tra cứu [đề M3](../../ARXIV_PROJECT_FULL.md#milestone-matching) khi cần xem đầy đủ định dạng nộp và tiêu chí chấm.
