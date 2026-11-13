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

- [x] **M1.** Bạn đề xuất model nào để bắt đầu? Model nhận từng cặp entry–reference hay cả danh sách candidates?

  **Gợi ý:** nêu một model chính, lý do chọn, nhãn dùng để học và điểm/đầu ra model trả về. Nếu có dùng pretrained model hoặc LLM thì nói rõ; chưa cần chốt mọi tham số.
- [x] **M2.** Bạn cần nhận gì từ Khánh và Nguyên để train? Entry không có match và entry chưa gán nhãn được xử lý thế nào?

  **Gợi ý:** minh họa một entry có một candidate đúng và nhiều candidate sai. Nói hướng xử lý nhiều cặp sai, ít cặp đúng; phần nào chưa biết thì để thành việc cần thử, không phải giải quyết ngay trong họp.
- [x] **M3.** Bạn đề xuất chọn bài cho train/valid/test thế nào để đúng đề và không lẫn cùng một bài giữa các tập?

  **Gợi ý:** nói cách chọn từ manual/automatic pool và giữ các versions cùng bài trong cùng tập. Validation dùng để chọn gì, test dùng lúc nào? Số bài bắt buộc đã ghi ở mục 4, không cần nghĩ lại.
- [ ] **M4.** Từ điểm model, bạn lấy top 5 và tính MRR@5 thế nào? Bạn muốn so kết quả với cách đơn giản nào?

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
    Bắt đầu với ba đặc trưng chính từ Nguyên: arXiv ID có trùng chính xác
    sau khi chuẩn hóa không, độ giống tiêu đề và độ giống tác giả. Với ID,
    phân biệt trùng, khác và thiếu ID ở mục BibTeX. ID dùng để so là ID của
    tài liệu được trích dẫn, có thể đọc từ URL arXiv trong mục BibTeX nếu có.
    Nối dữ liệu theo arXiv ID của bài chứa BibTeX, citation key và arXiv ID
    của ứng viên. Nhóm sẽ thêm đặc trưng bổ trợ ở lượt thử sau. Danh sách cụ thể
    sẽ chốt sau và kiểm tra bằng MRR@5 trên validation.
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
    Đáp án ở hạng 2 được 0,5 điểm. Ngoài top 5 hoặc no-match đã xác nhận được
    0 điểm. MRR@5 là trung bình trên các mục đã gán nhãn trong test.
    Baseline Khang đề xuất: ưu tiên mạnh arXiv ID trùng sau khi chuẩn hóa,
    tiếp đến là độ giống tiêu đề, rồi độ giống tác giả. Khi thiếu ID ở
    mục BibTeX, dùng tiêu đề và tác giả. Đây là thứ tự ưu tiên giữa các
    tín hiệu. Tác giả vẫn bổ trợ khi điểm tiêu đề khác nhau, và nhóm sẽ
    xét thêm đặc trưng phụ khi có dữ liệu.
    So baseline và model trên cùng split và ứng viên. Xem MRR@5 chung và
    riêng theo nguồn nhãn vì nhãn tự động có thể lặp lại lỗi của matcher.
Nhóm đồng ý dùng: Chưa có xác nhận của nhóm.
Còn chưa chốt: Cách kết hợp điểm trong baseline, cách xếp khi BibTeX có ID
                nhưng không có ứng viên trùng ID, và cách xử lý khi điểm
                cuối bằng nhau. Danh sách bài, đặc trưng phụ và cấu hình
                cân bằng nhãn sẽ chọn khi có dữ liệu để thử.
```

**Ví dụ chạy tay của Khang.** Dùng các reference có trong dữ liệu M1 của bài `2609.07258` và hai citation key trong `main.bib` của bài đó. Điểm, thứ hạng và mục `X` bên dưới là giả định để minh họa.

- Với baseline, giả sử một mục có URL chứa arXiv ID `2206.06994`. Việc trùng ID là tín hiệu mạnh nhất giúp ưu tiên ProcTHOR. Nếu mục thiếu ID và hai ứng viên có tiêu đề gần giống nhau, độ trùng tác giả có thể giúp phân biệt.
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

Hiện các file Python trong `src/matching/` chỉ là file trống giữ chỗ. Hoàn thiện khung và bảng task là bước chuẩn bị cho nhóm triển khai, chưa phải hoàn thành M3.
