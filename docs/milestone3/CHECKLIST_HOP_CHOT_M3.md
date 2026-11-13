# Checklist họp chốt hướng làm M3

Dựa trên [preM3 — phân việc tìm hiểu](preM3.md) và [đề M3 trong repo](../../ARXIV_PROJECT_FULL.md#milestone-matching).

Leader có thể dùng [câu hỏi vấn đáp dẫn vào checklist](CAU_HOI_VAN_DAP_M3.md) để nghe các bạn giải thích, thử ví dụ rồi chốt các mục bên dưới.

**Mục đích:** lấy những câu trả lời mấu chốt để sau họp chỉnh khung code và viết task cho từng người. Chưa yêu cầu code, chọn đủ tham số hay thiết kế file chi tiết.

**Cách trả lời:** mỗi câu vài dòng là được. Nói cách nhóm muốn làm; kèm ví dụ ngắn nếu cần. Nếu chưa biết thì ghi **chưa chốt**, không cần đoán. Cuối mỗi phần ghi cách nào nhóm đã đồng ý, cách nào mới là đề xuất.

Các dòng **gợi ý** giúp trả lời đủ ý, không phải thêm bài nghiên cứu. Thường mỗi câu chỉ cần 2–4 dòng; công thức hoặc ví dụ có thể ghi riêng. Những cách được nhắc trong câu hỏi là ví dụ để trao đổi, chưa phải lựa chọn đã chốt.

## Quy tắc bắt buộc khi dùng AI hỗ trợ trả lời

Các thành viên có thể dùng AI để trao đổi và soạn câu trả lời. AI phải tuân theo các quy tắc sau:

- Đọc phần phân việc liên quan trong `preM3.md` và câu hỏi/gợi ý trong checklist trước khi hỗ trợ trả lời.
- **Chỗ nào chưa rõ, thiếu thông tin hoặc có nhiều hướng chưa được chọn: hỏi lại người phụ trách, trao đổi và được người đó xác nhận rồi mới điền câu trả lời.** Không tự suy đoán, tự chọn phương án hoặc điền cho đủ checklist.
- Có thể giải thích và đề xuất lựa chọn để người phụ trách cân nhắc, nhưng phải phân biệt đề xuất của AI với cách người phụ trách đã chọn; không ghi đề xuất thành quyết định của nhóm.
- Nếu người phụ trách chưa chốt được, chỉ ghi **“chưa chốt”** kèm điểm cần làm rõ; không đánh dấu hoàn thành câu đó. Những câu khác đã rõ vẫn có thể tiếp tục.
- Không tự bịa dữ liệu, kết quả thử nghiệm, nguồn đã đọc, thời gian làm việc hoặc phân công. Ví dụ tự tạo/điểm giả định phải ghi rõ là minh họa.
- Trước khi điền bản cuối, tóm tắt cách hiểu và phương án trả lời để người phụ trách xác nhận. Chỉ ghi **“nhóm đồng ý dùng”** sau khi nhóm thực sự thống nhất.

Người dùng AI có thể yêu cầu: **“Hãy giúp tôi trả lời phần được giao trong checklist này. Điểm nào chưa rõ thì hỏi tôi và chốt lại với tôi trước khi điền; không tự suy hoặc chọn thay tôi.”**

## 1. Hỏi Khánh — Cleaning + Labelling

- [ ] **K1.** Bạn đề xuất làm sạch tên bài và tên tác giả bằng những bước nào?

  **Gợi ý:** nêu các bước chính cho title và authors; cách xử lý lệnh LaTeX, tên viết tắt hoặc thiếu thông tin. Cho một ví dụ trước/sau và nói thông tin nào cần giữ để tránh làm hai bài khác nhau trông giống nhau.
- [ ] **K2.** Khi gán nhãn tay, bạn dựa vào đâu để chọn reference đúng? Nếu chưa chắc thì xử lý thế nào?

  **Gợi ý:** xem title, authors, ID hay nguồn nào; khi nào đủ để kết luận match/no-match. Nói cách xử lý ca khó và ai kiểm lại, không đổi “chưa biết” thành “không match”.
- [ ] **K3.** Bạn đề xuất cách gán nhãn tự động nào? Khi không tìm thấy hoặc có hai reference gần giống thì làm gì?

  **Gợi ý:** mô tả thứ tự các bước, dấu hiệu để nhận match và một lỗi dễ gặp. Ngưỡng chưa thử thì ghi cần thử sau; nói cách kiểm lại một mẫu nhãn và hoàn tất ca khó để không bỏ sót entry của bài được chọn.
- [ ] **K4.** Bạn muốn cả nhóm gán nhãn và ghi đáp án bằng cách nào để phân biệt đã match, đã xác nhận không match và chưa kiểm tra?

  **Gợi ý:** dùng bảng tính hay công cụ gì; minh họa cách ghi bài, entry, reference đúng/trạng thái và nhãn tay hay tự động. Nêu cách chọn bài/entries để gán tay và chia người kiểm; chưa cần tự thiết kế schema code.

**Ví dụ mang tới:** một entry trước/sau cleaning → reference được chọn hoặc no-match → cách ghi đáp án. Nói một chỗ cách làm này dễ nhầm và cách kiểm lại.

**Trả lời:**

```text
K1:
K2:
K3:
K4:
Nhóm đồng ý dùng:
Còn chưa chốt:
```

## 2. Hỏi Nguyên — Feature Engineering

- [ ] **N1.** Bạn đề xuất 2–3 features nào để bắt đầu? Mỗi feature tính đơn giản thế nào?

  **Gợi ý:** với mỗi feature, ghi tên, dùng trường nào, cách tính và số lớn/nhỏ có ý nghĩa gì. Nêu một hạn chế và lý do chọn; chỉ dùng thông tin thực có ở hai phía.
- [ ] **N2.** Nếu thiếu title hoặc authors thì bạn đề xuất xử lý thế nào?

  **Gợi ý:** phân biệt “không có dữ liệu” với “có dữ liệu nhưng không giống”. Nếu title rất giống mà authors khác thì các features giúp model nhận ra thế nào?
- [ ] **N3.** Bạn cần dữ liệu gì từ Khánh và sẽ đưa những thông tin/con số gì cho Khang?

  **Gợi ý:** mô tả một mẫu đầu vào và một dòng đầu ra bằng lời, có cách biết đó là cặp entry–reference nào. Trao đổi với Khang để khớp dạng đầu vào model; nêu feature nào cần học từ train nếu có.

**Ví dụ mang tới:** một cặp đúng và một cặp sai, tính thử các features đã chọn. Nếu muốn dùng thêm hierarchy, embeddings hoặc thông tin khác thì nói rõ; chưa đề xuất dùng thì không tự đưa vào khung.

**Trả lời:**

**N1. Đề xuất đủ 7 feature để bắt đầu**

Với **mỗi cặp** BibTeX entry–candidate reference của cùng một bài, đề xuất tính **cùng lúc cả 7 cột** dưới đây: 3 tín hiệu chính (title, tác giả, ID), 2 cờ thiếu dữ liệu và 2 điểm bổ sung. Câu hỏi N1 gợi ý trình bày 2–3 feature cơ bản, nhưng phương án Nguyên đã chuẩn bị gồm đủ 7 cột:

| Thứ tự | Feature | Hiểu đơn giản và cách tính | Điểm cao/thấp nói gì? | Vì sao hữu ích; khi nào dễ sai; chi phí dự kiến |
| :---: | :--- | :--- | :--- | :--- |
| 1 | `title_jaccard` | So tập từ trong `bibtex.title` và `references.ref_title` sau khi làm sạch: số từ chung / số từ có trong ít nhất một title. | `1` là cùng tập từ; `0` là không chung từ. | Nhận ra title giống dù đổi thứ tự từ; hai bài khác nhau vẫn có thể chung nhiều từ. Chi phí thấp. |
| 2 | `author_jaccard` | So tập tác giả trong `bibtex.authors` và `references.ref_authors` sau khi chuẩn hóa tên, chẳng hạn họ + chữ cái đầu tên: số tác giả chung / số tác giả có ở ít nhất một bên. | `1` là cùng tập tác giả; `0` là không thấy tác giả chung. | Giúp phân biệt title gần giống; tên viết tắt, trùng họ hoặc thiếu tác giả dễ làm lệch điểm. Chi phí thấp. |
| 3 | `arxiv_id_signal` | Tìm **mã bài được trích dẫn** trong URL/journal/DOI arXiv của entry, bỏ hậu tố phiên bản rồi so với `references.ref_arxiv_id`. | Trùng mã: `+1`; entry không có mã để so: `0`; có mã nhưng khác: `-1`. | Mã trùng là dấu hiệu rất mạnh; thiếu mã không có nghĩa cặp sai. **Không** so `bibtex.arxiv_id` vì đó là mã bài đang trích dẫn. Chi phí rất thấp. |
| 4 | `title_missing` | Bằng `1` nếu một trong hai phía thiếu title; ngược lại bằng `0`. | `1` nghĩa là chưa đủ title để so, không phải title khác nhau. | Giúp model hiểu vì sao điểm so title bằng `0`; bản thân cờ này không xác định cặp đúng. Chi phí rất thấp. |
| 5 | `authors_missing` | Bằng `1` nếu một trong hai phía thiếu authors; ngược lại bằng `0`. | `1` nghĩa là chưa đủ tác giả để so, không phải tác giả khác nhau. | Giúp model hiểu vì sao điểm so tác giả bằng `0`; bản thân cờ này không xác định cặp đúng. Chi phí rất thấp. |
| 6 | `title_char_3gram` | Làm sạch hai title, bỏ khoảng trắng/dấu câu, cắt thành các cụm 3 ký tự liên tiếp; số cụm chung / số cụm có ở ít nhất một title. | Gần `1` là các đoạn chữ rất giống; gần `0` là ít đoạn giống. | Bổ sung cho cách so từ khi có lỗi gõ hoặc khác gạch nối; title khác nhau vẫn có thể chung nhiều cụm. Chi phí thấp đến vừa. |
| 7 | `author_coverage` | Dùng tập tác giả đã chuẩn hóa ở dòng 2: số tác giả chung / số tác giả của **danh sách ngắn hơn**. | Gần `1` nghĩa là phần lớn tác giả của danh sách ngắn cũng xuất hiện bên kia. | Hữu ích khi một bên chỉ ghi vài tác giả hoặc `et al.`; trùng một tác giả phổ biến cũng có thể đạt `1` oan. Chi phí thấp. |

Nếu thiếu title/authors, các điểm so tương ứng được đặt `0` và cờ thiếu ở dòng 4–5 được bật như N2. Khi triển khai, tính cả 7 cột; khi đánh giá, thử lần lượt title → thêm tác giả → thêm ID và 2 cờ thiếu → thêm điểm 3 ký tự → thêm độ phủ tác giả trên **cùng tập validation**. **Chưa có kết quả thử nghiệm chứng minh cả 7 cột đều cần giữ**. Các hướng dự phòng như so title rút gọn, khoảng cách sửa ký tự, TF-IDF hoặc chênh lệch năm chỉ thử nếu phân tích lỗi cho thấy cần, chưa thuộc 7 cột ban đầu. Công thức chi tiết, điều kiện thử hướng dự phòng và ví dụ tính tay nằm trong [ghi chú của Nguyên](nguyen_preM3.md#2-các-feature-đề-xuất-và-thứ-tự-dùng).

**N2. Thiếu title hoặc authors**

Nếu một bên thiếu title, đặt điểm so title bằng `0` và `title_missing = 1`; nếu một bên thiếu authors, đặt điểm so tác giả bằng `0` và `authors_missing = 1`. Nếu hai bên đều **có** dữ liệu mà không giống, điểm vẫn có thể bằng `0` nhưng cờ thiếu bằng `0`. Nhờ vậy model phân biệt được “không có thông tin để so” với “đã so và thấy khác”. Khi title giống nhưng authors khác, model sẽ nhìn cả điểm title cao **và** điểm author thấp; không tự gán nhãn `1` chỉ vì title cao.

**N3. Đầu vào từ Khánh và đầu ra cho Khang**

- Cần dữ liệu `bibtex` M2 và `references` M1 của **cùng publication**; quy tắc làm sạch title/tên tác giả cần thống nhất với Khánh trước khi tính. Khánh cung cấp đáp án đã gán nhãn cho các entry được chọn: candidate đúng, đã xác nhận không có candidate đúng, hoặc chưa kiểm tra; kèm nguồn nhãn tay/tự động. **Entry chưa kiểm tra không được coi là nhãn `0`.**
- Giao cho Khang một dòng cho mỗi cặp, có khóa `(arxiv_id, citation_key, ref_arxiv_id)` để biết đang so mục nào với bài nào, cộng 7 cột feature kể trên. Với các entry đã gán nhãn, nối thêm `label = 1` cho candidate đúng và `label = 0` cho các candidate sai; entry đã xác nhận không có match thì mọi candidate đều `0`. `label` là đáp án để học/đánh giá, **không phải feature** và không do điểm feature tự quyết định.
- Ví dụ từ [mẫu đã chuẩn bị](nguyen_preM3.md#3-ví-dụ-chạy-tay-trên-mẫu-thật-260201541): entry `liu2024visual` so với candidate `2304.08485` có đủ 7 cột theo thứ tự N1 là `(1; 1; 0; 0; 0; 1; 1)`. Cặp với `2310.03744` có `(0,5; 0,6; 0; 0; 0; 0,512; 0,75)`. ID bằng `0` ở cả hai cặp vì entry không có mã arXiv; cặp sai vẫn có `author_coverage = 0,75`, cho thấy không thể quyết định bằng một điểm riêng lẻ. Đây là **minh họa từ dữ liệu raw M1–M2**, chưa phải nhãn M3 đã được Khánh xác nhận.
- Các điểm so chuỗi và cờ thiếu có thể tính trực tiếp từ từng cặp, không cần học tham số từ nhãn. Nếu sau này thử TF-IDF hoặc cách có trọng số từ dữ liệu, chỉ học trọng số trên tập **train** rồi áp dụng cho validation/test. Trọng số kết hợp feature và ngưỡng dự đoán của model chưa được chốt; cần khớp dạng bảng đầu ra với Khang.

**Nhóm đồng ý dùng:** Chưa ghi nhận quyết định chung của nhóm trong tài liệu hiện có. Các mục N1–N3 ở trên là **đề xuất của Nguyên để mang tới buổi họp**.

**Còn chưa chốt:** Quy tắc cleaning cụ thể và cách bàn giao nhãn với Khánh; dạng đầu vào model, cách mã hóa `arxiv_id_signal`, trọng số/ngưỡng và bộ feature cuối cùng với Khang. Các lựa chọn này cần được thống nhất hoặc kiểm trên validation khi triển khai.

## 3. Hỏi Khang — Modeling + Evaluation

- [ ] **M1.** Bạn đề xuất model nào để bắt đầu? Model nhận từng cặp entry–reference hay cả danh sách candidates?

  **Gợi ý:** nêu một model chính, lý do chọn, nhãn dùng để học và điểm/đầu ra model trả về. Nếu có dùng pretrained model hoặc LLM thì nói rõ; chưa cần chốt mọi tham số.
- [ ] **M2.** Bạn cần nhận gì từ Khánh và Nguyên để train? Entry không có match và entry chưa gán nhãn được xử lý thế nào?

  **Gợi ý:** minh họa một entry có một candidate đúng và nhiều candidate sai. Nói hướng xử lý nhiều cặp sai, ít cặp đúng; phần nào chưa biết thì để thành việc cần thử, không phải giải quyết ngay trong họp.
- [ ] **M3.** Bạn đề xuất chọn bài cho train/valid/test thế nào để đúng đề và không lẫn cùng một bài giữa các tập?

  **Gợi ý:** nói cách chọn từ manual/automatic pool và giữ các versions cùng bài trong cùng tập. Validation dùng để chọn gì, test dùng lúc nào? Số bài bắt buộc đã ghi ở mục 5, không cần nghĩ lại.
- [ ] **M4.** Từ điểm model, bạn lấy top 5 và tính MRR@5 thế nào? Bạn muốn so kết quả với cách đơn giản nào?

  **Gợi ý:** nói cách xử lý dưới 5 candidates hoặc bằng điểm; tính thử đáp án ở hạng 2, ngoài top 5 và no-match. Nêu baseline muốn so, dùng cùng split/candidates; phân biệt kết quả dựa trên nhãn tay và nhãn tự động có thể sai.

**Ví dụ mang tới:** features + nhãn → điểm minh họa → top 5 → tính điểm. Chỉ cần hiểu cách làm; chưa cần model đã train hoặc cấu hình tối ưu.

**Trả lời:**

```text
M1:
M2:
M3:
M4:
Nhóm đồng ý dùng:
Còn chưa chốt:
```

## 4. Không cần nhóm tự thiết kế hết trong buổi họp

Các con số và định dạng đã ghi trong đề sẽ được dùng để soạn task, không cần mọi người trả lời lại:

- Nhóm 4 người: manual ít nhất 20 bài, mỗi bài ít nhất 20 labeled entries, tổng ít nhất 400 entries.
- Automatic: ít nhất 10% số bài ngoài manual pool và ít nhất 8 bài; gán mọi entry của bài được chọn.
- Valid và test: mỗi tập 4 bài manual + 4 bài automatic; train là những bài đã gán nhãn còn lại.
- Matching trong cùng publication; đánh giá top 5 bằng MRR@5.
- Nộp dataset Hugging Face đủ 6 bảng Parquet, repo public và poster PPTX một trang A2 dọc.

Tên hàm, cách tách file, schema nội bộ, cấu hình cụ thể và các bước kiểm tra chi tiết sẽ được soạn sau từ các câu trả lời và dữ liệu thật. Không yêu cầu nhóm tự nghĩ sẵn những thứ đó. Nếu còn lựa chọn làm thay đổi hướng đã chốt, sẽ hỏi lại, không tự quyết thay nhóm.

## 5. Sau họp gửi lại

Chỉ cần điền các ô trả lời trong file này, hoặc gửi câu trả lời theo mã **K1–K4, N1–N3, M1–M4, L1–L4**. Kèm ví dụ/ghi chú các bạn đã chuẩn bị nếu có.

Từ đó sẽ chỉnh sườn `src/matching/`, mô tả đầu vào/đầu ra giữa các phần và lập bảng task: người làm, file phụ trách, sản phẩm phải giao, phụ thuộc và điều kiện hoàn thành. Phần chưa chốt sẽ được ghi rõ để hỏi tiếp.

Hiện các file Python trong `src/matching/` chỉ là file trống giữ chỗ. Hoàn thiện khung và bảng task là bước chuẩn bị cho nhóm triển khai, chưa phải hoàn thành M3.
