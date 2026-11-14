# Checklist họp chốt hướng làm M3

**Tài liệu triển khai tiếp theo (14/11/2026):** [plan phân công M3](PHAN_CONG_MILESTONE_3_4_NGUOI.md), [hợp đồng dữ liệu](HOP_DONG_DU_LIEU_M3.md) và [hướng dẫn đầu vào](HUONG_DAN_BO_DAU_VAO_M3.md). Các câu trả lời gốc dưới đây được giữ nguyên; quyết định chưa xác nhận vẫn được liệt kê riêng trong hợp đồng.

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

- [x] **K1.** Bạn đề xuất làm sạch tên bài và tên tác giả bằng những bước nào?

  **Gợi ý:** nêu các bước chính cho title và authors; cách xử lý lệnh LaTeX, tên viết tắt hoặc thiếu thông tin. Cho một ví dụ trước/sau và nói thông tin nào cần giữ để tránh làm hai bài khác nhau trông giống nhau.
- [x] **K2.** Khi gán nhãn tay, bạn dựa vào đâu để chọn reference đúng? Nếu chưa chắc thì xử lý thế nào?

  **Gợi ý:** xem title, authors, ID hay nguồn nào; khi nào đủ để kết luận match/no-match. Nói cách xử lý ca khó và ai kiểm lại, không đổi “chưa biết” thành “không match”.
- [x] **K3.** Bạn đề xuất cách gán nhãn tự động nào? Khi không tìm thấy hoặc có hai reference gần giống thì làm gì?

  **Gợi ý:** mô tả thứ tự các bước, dấu hiệu để nhận match và một lỗi dễ gặp. Ngưỡng chưa thử thì ghi cần thử sau; nói cách kiểm lại một mẫu nhãn và hoàn tất ca khó để không bỏ sót entry của bài được chọn.
- [x] **K4.** Bạn muốn cả nhóm gán nhãn và ghi đáp án bằng cách nào để phân biệt đã match, đã xác nhận không match và chưa kiểm tra?

  **Gợi ý:** dùng bảng tính hay công cụ gì; minh họa cách ghi bài, entry, reference đúng/trạng thái và nhãn tay hay tự động. Nêu cách chọn bài/entries để gán tay và chia người kiểm; chưa cần tự thiết kế schema code.

**Ví dụ mang tới:** một entry trước/sau cleaning → reference được chọn hoặc no-match → cách ghi đáp án. Nói một chỗ cách làm này dễ nhầm và cách kiểm lại.

**Trả lời:**

```text
K1: Khánh đề xuất 3 bước làm sạch cơ bản:
    1. Title: bóc các lệnh wrapper LaTeX (\textbf{}, \emph{}, v.v.) giữ lại chữ bên
       trong, bóc dấu $ math mode giữ ký tự toán, giải mã ký tự đặc biệt (\& thành &),
       chuyển về chữ thường (lowercase) và gộp khoảng trắng thừa. Giữ lại số và dấu câu
       có nghĩa (như Part I/II, hai chấm subtitle) để tránh làm hai bài khác nhau trông
       giống nhau.
    2. Authors: tách danh sách tác giả (theo 'and' ở BibTeX), chuẩn hóa về dạng
       (họ, chữ cái đầu tên) để so sánh bền vững (ví dụ "A. Vaswani" và "Ashish Vaswani"
       đều thành "vaswani a"). Bỏ 'others'/'et al.' và bật cờ danh sách chưa đầy đủ.
    3. Dữ liệu thiếu: nếu thiếu year/doi thì giữ None, không điền số 0; nếu thiếu tác giả
       thì cậy vào độ trùng khớp tiêu đề.
K2: Khi gán nhãn tay, dựa vào 3 thông tin theo thứ tự ưu tiên:
    1. Mã định danh: nếu entry có DOI hoặc trích xuất được mã arXiv trùng với candidate.
    2. Tên bài: sau khi làm sạch có trùng khớp hoặc gần như trùng hoàn toàn.
    3. Tác giả và năm: trùng họ tác giả đầu và năm không lệch quá 1 năm (tính độ trễ
       giữa preprint arXiv và xuất bản kỷ yếu/tạp chí).
    - Kết luận MATCH khi tên bài và tác giả khớp rõ ràng.
    - Kết luận NO-MATCH khi đã rà soát hết danh sách candidates của bài đó mà không có
      bài nào khớp (do trích dẫn sách giáo khoa, trang web, hoặc bài không có trên arXiv).
    - Xử lý ca khó: không tự tiện đổi "chưa biết" thành no-match. Ghi nhận cờ need_review
      kèm lý do để thành viên khác trong nhóm kiểm tra chéo, chỉ chốt khi cả hai đồng thuận.
K3: Khánh chọn Phương án 1 — Kiểm tra từng cửa xét duyệt (Rule-based Cascade):
    - Cửa 1 (Mã số): trùng DOI hoặc mã arXiv trích xuất được -> chốt match ngay.
    - Cửa 2 (Khớp chính xác): tiêu đề sau làm sạch trùng 100% + trùng họ tác giả đầu
      + năm bằng nhau hoặc lệch <= 1 -> chốt match.
    - Cửa 3 (Khớp mờ có kiểm soát): tiêu đề giống đa số từ (>= 85-90%) + trùng ít nhất
      1 tác giả + năm tương thích -> chốt match.
    - Nếu qua cả 3 cửa mà không tìm thấy -> xác nhận NO-MATCH (toàn bộ candidates mang nhãn 0).
    - Ca khó / hai candidate gần giống: chuyển sang danh sách chờ duyệt tay để hoàn tất,
      đảm bảo không bỏ sót entry nào của publication tự động theo đúng yêu cầu đề bài.
    - Lỗi dễ gặp: hai bài cùng nhóm tác giả viết trong cùng năm (Part 1, Part 2) hoặc
      trùng tiêu đề nhưng khác tác giả; chặn bằng cách bắt buộc kiểm tra họ tác giả.
    - Kiểm tra chất lượng: rút mẫu ngẫu nhiên khoảng 20-30 entries tự động để gán tay
      kiểm chứng lại, mục tiêu đạt độ chuẩn xác (Precision) >= 98%.
K4: Đề xuất cả nhóm ghi nhận đáp án vào bảng tính (Google Sheets/CSV) hoặc JSONL:
    - Mỗi dòng ứng với một entry, gồm các cột: arxiv_id (bài chứa), citation_key,
      status (MATCH / NO_MATCH / PENDING), groundtruth_arxiv_id (mã arXiv đúng hoặc None),
      label_source (manual / automatic), annotator (người gán/kiểm tra).
    - Phân biệt rõ: MATCH là có candidate đúng; NO_MATCH là đã kiểm tra và xác nhận
      không có trong pool; PENDING là chưa kiểm tra (tuyệt đối không đưa vào train).
    - Phân chia: mỗi người trong 4 người nhận 5 bài gán tay (mỗi bài >= 20 entries) để
      đạt đủ chỉ tiêu 20 bài / 400 entries của đề. Chọn chung 1 bài để cả nhóm cùng gán
      nhằm đo độ đồng thuận giữa các thành viên.
Nhóm đồng ý dùng: Chưa có xác nhận chính thức của nhóm. Các mục K1–K4 là đề xuất của
                Khánh mang tới buổi họp.
Còn chưa chốt: Ngưỡng tỷ lệ từ trùng ở Cửa 3, danh sách 20 bài cụ thể phân công cho
                4 người và định dạng file ghi nhãn cuối cùng (Sheets hay JSONL).
```

**Ví dụ mang tới của Khánh.** Minh họa từ entry trích dẫn của bài `2609.07258` và tình huống giả định:

- **Entry 1 (`deitke2022`):**
  - Gốc: `title = {ProcTHOR: Large-Scale Embodied AI Using \textbf{Procedural} Generation}`, `authors = {Matt Deitke and Eli VanderBilt and ...}`, `year = 2022`.
  - Sau clean: `title = "procthor large-scale embodied ai using procedural generation"`, `authors = [("deitke", "m"), ("vanderbilt", "e"), ...]`, `year = 2022`.
  - So với candidate `2206.06994`: tiêu đề khớp 100%, họ tác giả đầu `deitke` trùng, năm $2022 = 2022$ $\to$ Qua Cửa 2, chốt MATCH. Ghi nhận: `status = MATCH`, `groundtruth_arxiv_id = "2206.06994"`.
- **Entry 2 (`goodfellow2016deep` - Trích dẫn sách giáo khoa):**
  - Gốc: `title = {Deep Learning}`, `authors = {Ian Goodfellow and Yoshua Bengio}`, `year = 2016`.
  - Candidates trong bài không có cuốn sách này trên arXiv $\to$ Không qua được bất kỳ cửa nào $\to$ Chốt NO-MATCH. Ghi nhận: `status = NO_MATCH`, `groundtruth_arxiv_id = null`.
- **Chỗ dễ nhầm và cách kiểm lại:** Bài báo có tiêu đề sửa đổi nhỏ giữa bản preprint và bản kỷ yếu (ví dụ thêm phụ đề sau dấu hai chấm). Nếu Cửa 2 trượt thì Cửa 3 sẽ bắt được nhờ điểm trùng từ cao và trùng họ tác giả. Kiểm tra lại bằng cách rút mẫu kiểm tra chéo giữa các thành viên.

## 2. Hỏi Nguyên — Feature Engineering

- [x] **N1.** Bạn đề xuất 2–3 features nào để bắt đầu? Mỗi feature tính đơn giản thế nào?

  **Gợi ý:** với mỗi feature, ghi tên, dùng trường nào, cách tính và số lớn/nhỏ có ý nghĩa gì. Nêu một hạn chế và lý do chọn; chỉ dùng thông tin thực có ở hai phía.
- [x] **N2.** Nếu thiếu title hoặc authors thì bạn đề xuất xử lý thế nào?

  **Gợi ý:** phân biệt “không có dữ liệu” với “có dữ liệu nhưng không giống”. Nếu title rất giống mà authors khác thì các features giúp model nhận ra thế nào?
- [x] **N3.** Bạn cần dữ liệu gì từ Khánh và sẽ đưa những thông tin/con số gì cho Khang?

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

- [x] **M1.** Bạn đề xuất model nào để bắt đầu? Model nhận từng cặp entry–reference hay cả danh sách candidates?

  **Gợi ý:** nêu một model chính, lý do chọn, nhãn dùng để học và điểm/đầu ra model trả về. Nếu có dùng pretrained model hoặc LLM thì nói rõ; chưa cần chốt mọi tham số.
- [x] **M2.** Bạn cần nhận gì từ Khánh và Nguyên để train? Entry không có match và entry chưa gán nhãn được xử lý thế nào?

  **Gợi ý:** minh họa một entry có một candidate đúng và nhiều candidate sai. Nói hướng xử lý nhiều cặp sai, ít cặp đúng; phần nào chưa biết thì để thành việc cần thử, không phải giải quyết ngay trong họp.
- [x] **M3.** Bạn đề xuất chọn bài cho train/valid/test thế nào để đúng đề và không lẫn cùng một bài giữa các tập?

  **Gợi ý:** nói cách chọn từ manual/automatic pool và giữ các versions cùng bài trong cùng tập. Validation dùng để chọn gì, test dùng lúc nào? Số bài bắt buộc đã ghi ở mục 4, không cần nghĩ lại.
- [x] **M4.** Từ điểm model, bạn lấy top 5 và tính MRR@5 thế nào? Bạn muốn so kết quả với cách đơn giản nào?

  **Gợi ý:** nói cách xử lý dưới 5 candidates hoặc bằng điểm; tính thử đáp án ở hạng 2, ngoài top 5 và no-match. Nêu baseline muốn so, dùng cùng split/candidates; phân biệt kết quả dựa trên nhãn tay và nhãn tự động có thể sai.

**Ví dụ mang tới:** features + nhãn → điểm minh họa → top 5 → tính điểm. Chỉ cần hiểu cách làm; chưa cần model đã train hoặc cấu hình tối ưu.

**Trả lời:**

```text
M1: Khang đề xuất train Logistic Regression trước để lấy mốc, rồi so với
    XGBoost Classifier và LambdaMART trên cùng tập validation. Hai mô hình
    phân loại học trên từng cặp BibTeX–reference có nhãn 0/1. LambdaMART
    học thứ tự ứng viên trong từng mục BibTeX. Cả ba chấm điểm từng ứng viên.
M2: Nhận từ Khánh arXiv ID của bài chứa BibTeX, citation key, reference đúng
    hoặc trạng thái no-match/chưa gán nhãn, và nguồn nhãn tay/tự động.
    Ba đặc trưng chính từ Nguyên là arxiv_id_signal (+1 trùng, 0 thiếu,
    -1 khác sau khi chuẩn hóa), title_jaccard và author_jaccard (đều từ 0
    đến 1). So ID của tài liệu được trích dẫn với ID của ứng viên.
    Nối dữ liệu theo arXiv ID của bài chứa BibTeX, citation key và arXiv ID
    của ứng viên. Nguyên đề xuất bàn giao thêm title_missing, authors_missing,
    title_char_3gram và author_coverage. Thử thêm từng nhóm đặc trưng và so
    MRR@5 trên cùng validation để quyết định giữ cột nào cho model.
    Ví dụ, nếu B đúng trong [A, B, C] thì nhãn là [0, 1, 0]. No-match đã xác
    nhận có toàn nhãn 0. Mục chưa gán nhãn không vào train hoặc tính MRR@5.
    Nếu có quá nhiều cặp 0, có thể thử tăng trọng số cặp đúng với mô hình
    phân loại. Cách cân bằng cụ thể chưa chốt, cần thử trên validation.
M3: Chia theo arXiv ID của bài chứa BibTeX, giữ mọi version và entry của một
    bài trong cùng tập. Validation và test mỗi tập lấy 4 bài gán tay và 4 bài
    gán tự động, không dùng lại bài giữa hai tập. Train dùng các bài đã gán
    nhãn còn lại. Dùng validation chọn mô hình/cấu hình, test để báo cáo sau
    khi đã chốt. Danh sách bài cụ thể sẽ lấy từ hai pool nhãn.
M4: Xếp điểm giảm dần trong từng mục BibTeX, giữ tối đa 5 arXiv ID ứng viên
    khác nhau của cùng bài. Thiếu ứng viên thì điền null ở các vị trí còn lại.
    Khi bằng điểm cuối, xếp theo arXiv ID ứng viên đã chuẩn hóa tăng dần.
    Đáp án ở hạng 2 được 0,5 điểm. Ngoài top 5 hoặc no-match đã xác nhận được
    0 điểm. MRR@5 là trung bình trên các mục đã gán nhãn trong test.
    Baseline thử đầu tiên: đưa ứng viên có arxiv_id_signal = +1 lên trước,
    rồi xếp theo điểm 0,7 × title_jaccard + 0,3 × author_jaccard. Tiêu đề
    có trọng số cao hơn, tác giả vẫn có thể đổi thứ hạng khi tiêu đề gần
    nhau. Khi mục thiếu ID hoặc danh sách không có ID trùng, xếp bằng điểm
    tiêu đề và tác giả. Trường hợp có ID nhưng không tìm thấy ứng viên trùng
    được ghi lại để đối chiếu với Khánh, không tự gán nhãn no-match.
    Tỷ lệ 0,7/0,3 là cấu hình thử. Các cột bổ trợ sẽ được kiểm trên validation.
    So baseline và model trên cùng split và ứng viên. Xem MRR@5 chung và
    riêng theo nguồn nhãn vì nhãn tự động có thể lặp lại lỗi của matcher.
Nhóm đồng ý dùng: Chưa có xác nhận của nhóm.
Còn chưa chốt: Danh sách bài từng tập, trọng số baseline cuối cùng, bộ
                đặc trưng giữ lại và cấu hình cân bằng nhãn. Chọn sau
                khi có dữ liệu để thử.
```

**Ví dụ chạy tay của Khang.** Ví dụ baseline dùng điểm feature của Nguyên và một tình huống giả định có ID trùng. Ví dụ MRR@5 dùng hai mục BibTeX có thật của bài `2609.07258`, với điểm dự đoán, thứ hạng và mục `X` giả định.

- Với baseline, giả sử một mục có URL chứa arXiv ID `2206.06994`. ProcTHOR đứng đầu nhờ trùng ID. Nếu mục thiếu ID, dùng mẫu `liu2024visual` của Nguyên: ứng viên `2304.08485` được `0,7 × 1 + 0,3 × 1 = 1,00`, còn `2310.03744` được `0,7 × 0,5 + 0,3 × 0,6 = 0,53`. Mẫu này minh họa cách xếp điểm trước khi có nhãn M3 chính thức.
- Với `deitke2022`, ứng viên ProcTHOR (`2206.06994`) đúng vì khớp tên bài và tác giả. Nếu Nguyên tính điểm tiêu đề `1,00` và tác giả `0,90`, cặp này có nhãn `1`. Một ứng viên khác như SpatialVLM (`2401.12168`) có nhãn `0`. Giả sử model chấm SpatialVLM `0,91`, ProcTHOR `0,87` và các ứng viên còn lại thấp hơn. Top 5 minh họa là `[2401.12168, 2206.06994, 2306.09310, 2406.11824, 1810.12440]`. Đáp án đúng đứng thứ 2, được `0,5`.
- Với `yeshwanth2023scannet++`, giả sử đáp án đúng `2308.11417` đứng hạng 6, mục đó được `0`. Mục giả định `X` đã xác nhận không có reference khớp cũng được `0`.
- Nếu tập test minh họa chỉ có ba mục này, **MRR@5 = (0,5 + 0 + 0) / 3 ≈ 0,167**.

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

Cập nhật 14/11/2026: contracts/inputs/samples đã có và tests đầu vào chạy được; các module nghiệp vụ trong `src/matching/` còn trống. Mỗi người có folder mẫu cố định `data-M3/<tên>/` với F0/F1/F2 phù hợp và real_train một bài thật đã nối M1 từ preparationM2 (33 entries, 15 candidates); AI đọc trực tiếp, không yêu cầu sinh lại. Lead xác nhận scope nhóm 20.000 bài; M=20 thì automatic≥1.998. Xem hướng dẫn đầu vào hiện hành. Hoàn thiện khung và bảng task là bước chuẩn bị cho nhóm triển khai, chưa phải hoàn thành M3.
