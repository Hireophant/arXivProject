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

```text
N1:
N2:
N3:
Nhóm đồng ý dùng:
Còn chưa chốt:
```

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

## 4. Leader hỏi cả nhóm — để chia task làm được

- [ ] **L1.** Nhóm dùng bản dữ liệu M1–M2 nào, nằm ở đâu? Có lỗi hoặc phần chưa xong nào phải xử lý trước không?

  **Gợi ý:** đưa đường dẫn/link bản chung và chọn một bài làm mẫu. Nếu chưa biết số lượng bài/entries hoặc schema thì chỉ nơi kiểm tra và người hỗ trợ; không cần ngồi đếm hay nhớ tên cột trong cuộc họp.

- [ ] **L2.** Nhóm muốn chạy ở đâu và bằng gì: Colab/local, notebook/lệnh chạy? Cách đề xuất có cần thư viện, pretrained model hoặc LLM nào không?

  **Gợi ý:** nêu môi trường mọi người dùng được và giới hạn thực tế nếu có, như chỉ CPU hoặc không dùng dịch vụ trả phí. Thư viện nào chưa chọn thì ghi chưa chọn, không cần chốt phiên bản ngay.

- [ ] **L3.** Mỗi người muốn nhận phần triển khai nào, có thể dành bao nhiêu thời gian và xong khi nào? Ai nhận gán nhãn tay, tích hợp/kiểm tra, dataset Hugging Face và poster?

  **Gợi ý:** ghi mong muốn và thời gian của từng người, phần nào cần phối hợp. Nhớ người phụ trách tài liệu/hướng dẫn chạy; đây là thông tin để soạn bảng phân công sau, chưa bắt nhóm chia sẵn từng file hay viết tiêu chí nghiệm thu.

- [ ] **L4.** Deadline và hướng dẫn mới của thầy/trợ giảng là gì? Có điểm nào của đề nhóm chưa rõ cần hỏi lại không?

  **Gợi ý:** ghi hạn nộp/duyệt poster và thông báo mới nếu có. Những điểm chưa rõ về nhãn, đánh giá hoặc xuất dữ liệu ghi thành câu hỏi gửi thầy/trợ giảng; không tự chọn cách hiểu thay.

**Trả lời:**

```text
L1:
L2:
L3: Tên — phần muốn nhận — thời gian có thể làm — hạn dự kiến
L4:
Nhóm đã thống nhất:
Còn chưa chốt:
```

## 5. Không cần nhóm tự thiết kế hết trong buổi họp

Các con số và định dạng đã ghi trong đề sẽ được dùng để soạn task, không cần mọi người trả lời lại:

- Nhóm 4 người: manual ít nhất 20 bài, mỗi bài ít nhất 20 labeled entries, tổng ít nhất 400 entries.
- Automatic: ít nhất 10% số bài ngoài manual pool và ít nhất 8 bài; gán mọi entry của bài được chọn.
- Valid và test: mỗi tập 4 bài manual + 4 bài automatic; train là những bài đã gán nhãn còn lại.
- Matching trong cùng publication; đánh giá top 5 bằng MRR@5.
- Nộp dataset Hugging Face đủ 6 bảng Parquet, repo public và poster PPTX một trang A2 dọc.

Tên hàm, cách tách file, schema nội bộ, cấu hình cụ thể và các bước kiểm tra chi tiết sẽ được soạn sau từ các câu trả lời và dữ liệu thật. Không yêu cầu nhóm tự nghĩ sẵn những thứ đó. Nếu còn lựa chọn làm thay đổi hướng đã chốt, sẽ hỏi lại, không tự quyết thay nhóm.

## 6. Sau họp gửi lại

Chỉ cần điền các ô trả lời trong file này, hoặc gửi câu trả lời theo mã **K1–K4, N1–N3, M1–M4, L1–L4**. Kèm ví dụ/ghi chú các bạn đã chuẩn bị nếu có.

Từ đó sẽ chỉnh sườn `src/matching/`, mô tả đầu vào/đầu ra giữa các phần và lập bảng task: người làm, file phụ trách, sản phẩm phải giao, phụ thuộc và điều kiện hoàn thành. Phần chưa chốt sẽ được ghi rõ để hỏi tiếp.

Hiện các file Python trong `src/matching/` chỉ là file trống giữ chỗ. Hoàn thiện khung và bảng task là bước chuẩn bị cho nhóm triển khai, chưa phải hoàn thành M3.
