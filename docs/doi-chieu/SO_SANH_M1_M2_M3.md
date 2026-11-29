# Hai nhóm làm tốt hơn ở đâu trong đồ án arXiv?

Sau lượt đối chiếu này, nhóm đã áp dụng một số thay đổi và đo lại trên cùng dữ liệu. [Kết quả trước và sau ở M1, M2, M3](THU_NGHIEM_TRUOC_SAU.md)

Đối chiếu ngày 29/11/2026. Nhóm mình là Danh, Khang, Khánh và Nguyên, repo `Hireophant/arXivProject`, nhánh `master` tại `16d4c62`. Nhóm bạn là nhóm 2, repo `VincesPowder/hcmus-project-arxiv`, nhánh `main` tại `d1f2bdb`. Hai nhóm được giao hai tập 20.000 ID khác nhau. Các số về chất lượng model dưới đây gồm cả một phép thử trên **cùng đầu vào, cùng tập ứng viên và cùng đáp án**.

| Câu hỏi | Kết luận để nhóm dùng khi chuẩn bị poster |
|---|---|
| Bên nào tải được nhiều bài hơn? | Hai bên tìm đủ 20.000 bài. Nhóm bạn xử lý đủ trạng thái nguồn của mọi version và có nhiều version TeX hơn. Nhóm mình có tỷ lệ version có TeX cao hơn, giữ nhiều file TeX/Bib hơn, còn 131 version tải thất bại. |
| Bên nào thu được nhiều references hơn? | Trong bảng nộp, nhóm bạn hơn 5.832 dòng có arXiv ID. Nhóm mình có dữ liệu tốt hơn về ngày nộp v1 và không có khóa tham chiếu trùng trong bản xuất đã kiểm. |
| Bên nào parse tốt hơn? | Nhóm bạn có độ phủ version cao hơn và nhiều BibTeX hơn. Nhóm mình có nhiều bài có ít nhất một BibTeX hơn, ít entry thiếu tác giả hơn và truy được lý do loại từng bài. Cần chấm cây trên cùng nguồn TeX để kết luận bên nào đúng cấu trúc hơn. |
| Bên nào có model tốt hơn? | Nhóm bạn **đã làm M3**, đã có predictions thật. Trên bốn bản Hugging Face mới nhất tìm được, nhóm bạn đạt 234/234, nhóm mình đạt 233/234 khi chạy trên chính bài của họ. Chênh một ca do bước làm sạch. Trên bản có nhãn manual của Tạo, nhóm mình đạt 0,850 so với 0,800 của nhóm bạn trên cùng 20 cặp. Chưa có bên thắng chung. |
| Việc nào ảnh hưởng điểm nhất? | Đối chiếu 400 quyết định manual của nhóm mình với hướng dẫn thầy ở Q&A. Chỉ 198 quyết định có reference khớp, và **chưa bài nào trong 20 bài có đủ 20 cặp khớp**. |

## M1 · Khám phá, tải source và references

| Chỉ số toàn nhóm | Nhóm mình | Nhóm bạn |
|---|---:|---:|
| Bài tìm thấy / được giao | 20.000 / 20.000 | 20.000 / 20.000 |
| Version trong metadata | 27.608 | 29.085 |
| Version lấy được TeX | 26.234 (95,02%) | 27.492 (94,52%) |
| Version xác nhận không có TeX | 1.243 | 1.593 |
| Version thất bại hoặc thiếu trạng thái nguồn | 131 | 0 theo bảng trạng thái công bố |
| Độ phủ trạng thái nguồn đã giải quyết, gồm TeX và không TeX | 27.477 / 27.608 (99,53%) | 29.085 / 29.085 (100%) |
| File source lọc giữ | 129.211 | 128.154, gồm 105.841 TeX và 22.313 Bib |
| Raw references trong các job đã xác nhận | 734.157 trên 19.963 bài xử lý references thành công | Chưa thấy tổng raw tương ứng cho 4 range |
| Dòng references có arXiv ID trong bộ xuất cuối | 366.253 | 372.085 |
| Bài có ít nhất một reference trong bộ xuất | 17.288 (86,44%) | 17.441 (87,21%) |
| Cặp (bài trích dẫn, arXiv ID được trích) duy nhất | 366.253 | 372.084 |

Nhóm bạn có thêm 1.258 version TeX vì corpus của họ có thêm 1.477 version trong metadata. Nhóm mình vẫn thu được nhiều hơn 1.057 file source. Trong 37 bài mà nhóm mình thiếu kết quả references đã xác minh có 33 lượt không tìm thấy trên dịch vụ, 3 lượt partial và 1 lượt lỗi. 2.675 bài đã kiểm và có pool rỗng là một trạng thái riêng. Book M1 ghi 366.416 dòng arXiv trên snapshot crawl, còn số dùng cho so sánh bảng nộp là 366.253 trên bản xuất M3. [Thống kê crawl nhóm mình](https://github.com/Dangkhanh01/arXiv-report/blob/ee000c3848fc496d543bc1e73db13d12d74644cb/book/data/summary.json) · [Kiểm kê 12 tài khoản](../milestone3/COMMON_INVENTORY_M3_HANDOFF.md) · [Book M1 nhóm bạn](https://denver1106.github.io/hcmus-project-arxiv/milestone1.html)

Về chất lượng metadata, nhóm mình phân trang Semantic Scholar, giữ raw references, tra ngày v1 bằng nguồn arXiv có provenance và có receipt để retry. Cả 366.253 dòng xuất có tiêu đề, danh sách tác giả và ngày tham chiếu. Code crawler chính của nhóm bạn lấy references lồng trong truy vấn bài hoặc batch, điền ngày bằng ngày xuất bản S2 và fallback về năm. Đếm trên bốn gói công khai có 733 dòng ngày chỉ gồm bốn chữ số. Đây là lợi thế cụ thể của nhóm mình nếu cần phân tích thời gian hoặc phân biệt bản preprint với bản tạp chí. Số references giữa hai corpus phụ thuộc cả lĩnh vực và độ phủ Semantic Scholar. [Crawler nhóm mình](../../src/crawling/references.py) · [Thiết kế ngày v1](../milestone1/TOI_UU_REFERENCE_DATES.md) · [Crawler nhóm bạn](https://github.com/VincesPowder/hcmus-project-arxiv/blob/d1f2bdb/src/crawler_references.py) · [Cách nhóm bạn xuất ngày](https://github.com/VincesPowder/hcmus-project-arxiv/blob/d1f2bdb/src/crawler_tables.py)

Về hiệu năng, Book nhóm mình tổng hợp 107 lượt cold/mixed, 970.144 giây wall time cộng dồn, peak 612.532.224 byte (584 MiB), giữ 5,42 GB TeX/Bib. Book nhóm bạn công bố khoảng 73.153 giây cho bốn lượt, peak khoảng 418 MB và 6,35 GB cho cả corpus. Nhóm bạn báo ít thời gian hơn. Phạm vi lưu trữ, số lượt resume, cache và chi phí tra ngày khác nhau, nên tỷ số hai thời gian chưa đo được mức tăng tốc của crawler. [Benchmark nhóm mình](https://github.com/Dangkhanh01/arXiv-report/blob/ee000c3848fc496d543bc1e73db13d12d74644cb/book/data/benchmark.json) · [Benchmark nhóm bạn](https://denver1106.github.io/hcmus-project-arxiv/milestone1.html)

## M2 · Cấu trúc LaTeX, dedup và đầu ra thực tế

Đối chiếu snapshot **schema 21 của cả 12 tài khoản** với lượt **m2_full_v5** của nhóm bạn. Notebook hiện hành của nhóm mình gọi `src/m2`. Các báo cáo pilot schema 18–20 và `src/parsing` có giá trị lịch sử, nhưng không đại diện cho toàn bộ bản xuất này. [Book M2 nhóm mình](https://dangkhanh01.github.io/arXiv-report/content/milestone2/04_m2_stats.html) · [Snapshot M2 nhóm bạn](https://github.com/VincesPowder/hcmus-project-arxiv/blob/d1f2bdb/HUONG_DAN_NHOM_M3.md)

| Chỉ số | Nhóm mình | Nhóm bạn |
|---|---:|---:|
| Version trạng thái parsed / mọi version | 25.037 / 27.608 (90,69%) | 27.487 / 29.085 (94,51%) |
| Version parsed / version M1 lấy được TeX | 25.037 / 26.234 (95,44%) | 27.487 / 27.492 (99,98%) |
| Trạng thái còn lại | 1.243 empty, 1.183 partial, 131 blocked, 14 failed | 1.593 empty, 4 no_root, 1 timeout |
| Elements sau dedup được xuất | 8.900.012 | 9.913.475 |
| Cạnh hierarchy được xuất | 11.531.959 | 13.309.173 |
| BibTeX sau dedup được xuất | 812.721 | 904.091 |
| Bài có ít nhất một dòng BibTeX | **17.805** | 17.045 |
| BibTeX thiếu tiêu đề | 32.325 (3,98%) | **31.914 (3,53%)** |
| BibTeX thiếu danh sách tác giả | **5.415 (0,67%)** | 34.909 (3,86%) |

Nhóm mình xuất 18.902/20.000 bài qua cổng chất lượng. Trong 1.098 bài bị loại có 717 bài còn citation chưa nối được, 260 bài có version partial, 110 bài chưa qua điều kiện xuất và 11 bài có version thất bại. Trên phần qua cổng, 1.127.353 BibTeX trước dedup còn 812.721. Nhóm bạn xử lý đủ 20.000 publication ở cấp runner, giữ dữ liệu có ích ngay cả khi một version lỗi hoặc một citation còn mơ hồ. Họ ghi nhận 118.168 tổ hợp bài/version/key chưa resolve và 74 bài có key xung đột, rồi loại 74 bài khỏi pool chọn M3. Hai chính sách xuất giải thích một phần chênh lệch. Số dòng còn phụ thuộc độ dài bài, số version và cách tách câu. [Kết quả từng bài của nhóm mình](https://github.com/Dangkhanh01/arXiv-report/blob/ee000c3848fc496d543bc1e73db13d12d74644cb/book/data_m2/papers.csv) · [Giới hạn do nhóm bạn công bố](https://huggingface.co/datasets/billie1710/ArXiv-LaTeX-Corpus-HCMUS/blob/9e239a0790e0d1cb7b46196d1ba1780713a3a227/README.md)

Hai nhóm đều có code chọn root, lần theo include, xây cây, thống nhất citation key và dedup liên phiên bản. Nhóm mình có thể cứu bibliography thiếu bằng nguồn đối chiếu riêng với receipt của M1. Nhóm bạn giải thích rõ thứ tự thống nhất key → đổi cite → dedup text, và giữ được hai lần xuất hiện của một câu giống nhau trong cùng version. Một kiểm tra tiếp theo có sức phân biệt là chấm tay **cùng bài** có nhiều root, câu lặp, bibliography dùng chung và key xung đột, đối chiếu cây cha–con và cite sau đổi tên. Hiện chưa có bộ cây chuẩn chung để tính độ chính xác cấu trúc. [Notebook M2 nhóm mình](../../src/notebooks/milestone2.ipynb) · [Assembler nhóm bạn](https://github.com/VincesPowder/hcmus-project-arxiv/blob/d1f2bdb/src/assemble.py) · [Pipeline nhóm bạn](https://github.com/VincesPowder/hcmus-project-arxiv/blob/d1f2bdb/src/pipeline.py)

12 lượt M2 nhóm mình báo tổng 5.023 giây parse, 348 giây export, peak lớn nhất khoảng 2.292 MB. Đây là thời gian parse/export, không gồm toàn bộ staging, phục hồi qua mạng và chuyển Drive. Nhóm bạn có monitor và lệnh benchmark, nhưng chưa xác minh được số wall time/RAM của chính lượt v5 đủ 20.000 bài từ tài liệu đã kiểm. Chưa xếp hạng tốc độ M2. [12 receipt benchmark](https://github.com/Dangkhanh01/arXiv-report/blob/ee000c3848fc496d543bc1e73db13d12d74644cb/book/data_m2/runs.csv) · [Book M2 nhóm bạn](https://denver1106.github.io/hcmus-project-arxiv/milestone2.html)

## M3 · Nhãn, mô hình và cách chấm của thầy

**Câu 4 trong Q&A làm thay đổi kết luận.** Trang đề mô tả cả các hàng toàn âm của ma trận ứng viên. Khi sinh viên hỏi trực tiếp về quota manual và mẫu số MRR@5, thầy giải thích cả hai tính trên **cặp entry–reference ghép được**. Một mục đã rà nhưng không có reference vẫn hữu ích cho huấn luyện hoặc phân tích độ phủ. Khi báo điểm theo Q&A, chỉ mục có đáp án mới vào mẫu số. Test và valid mỗi tập có 4 bài manual + 4 bài automatic cho nhóm 4 người. [Đề M3](https://hcmus-cs-ta.github.io/lab-book/intro-ds/statement/matching/) · [Q&A của thầy, câu 4 và 5](https://docs.google.com/spreadsheets/d/1D9JuNExdR3Mh0_8G1thL2p-7fMevDy7uOMPlnh_p51Q/edit#gid=1061532440)

| Nội dung | Nhóm mình | Nhóm bạn |
|---|---|---|
| Selection và split | 20 manual + 1.998 auto. Train 2.002 bài, valid 8, test 8 | 20 manual + 2.000 auto. Train 2.004 bài, valid 8, test 8. Đã bỏ 16 dòng dự phòng khi đếm |
| Nhãn manual | 400 mục được rà, **198 MATCH + 202 NO_MATCH**. Mỗi bài có 0–19 MATCH. Số MATCH theo người gán lần lượt là Danh 47, Khang 41, Khánh 73, Nguyên 37 | Số cặp có đáp án tìm được cho 5 bài của từng người gồm Khôi 148 trong Parquet, Ngọc 138 trong output notebook và Tạo 144 trong bản HF có manual. Cả ba bộ đều đạt ngưỡng số lượng từng bài. Chưa xác minh đủ bộ nhãn của Vinh. Card của Khôi ghi sinh viên xác nhận 3/148 cặp, 145 cặp do Codex rà hộ, cần phân biệt với nhãn do người xác nhận |
| Phủ automatic | 90.000 quyết định, gồm 35.159 MATCH, có lưu lý do và audit. Đủ mức 1.998 bài khi tính toàn nhóm. Theo range của Danh/Khang/Khánh/Nguyên là 533/504/464/497 bài | Selection có 500 bài automatic cho từng người. Matcher dùng ID hoặc metadata có ngưỡng và khoảng cách với ứng viên thứ hai. Chính sách abstain giúp tránh khẳng định cặp chưa rõ |
| Feature và model | 7 feature, baseline cố định và 10 cấu hình huấn luyện, gồm cả LambdaMART. Validation hòa, khóa Logistic Regression `C=1`. Lấy mẫu âm ở train, xếp toàn bộ ứng viên khi chấm | Code có 21 feature cơ bản + 10 feature tương đối, gồm thứ hạng trong bài, khoảng cách với ứng viên tốt nhất, năm và mức khớp tên. Có LightGBM LambdaRank, LR, heuristic và ablation. Card Khôi ghi train/valid riêng range của mình |
| Dữ liệu có thể kiểm | 4 gói staging, mỗi gói đủ 6 bảng, tổng 91.073 predictions. Đã kiểm số dòng của Parquet trong bản chạy 26/11 và tìm được HF công khai của Khang | Tìm được HF của cả 4 người, tổng 95.395 predictions ở 4 gói chính. Có một gói khác của Tạo. Một số gói thiếu ground truth manual dù có hàng prediction |

Quota manual của nhóm mình còn thiếu **ít nhất 202 cặp đúng** nếu giữ nguyên các cặp đã xác minh. Ba bài hiện có 0 MATCH chỉ có 3, 5 và 3 ứng viên trong pool. Nên kiểm tra khả năng có 20 cặp thật ngay ở bước chọn bài. Mỗi người đã xử lý 5 bài manual, nhưng phân theo *chủ sở hữu range* thì số bài là 7/4/4/5. Nếu nộp theo range từng người, nên ghi rõ người gán và chủ range, đồng thời đối chiếu cả quota automatic theo cách tính từng thành viên trong Q&A. [Selection đã khóa](../../data-M3/handoff/khang-20261120/locked/publications.csv) · [Bốn bộ nhãn manual](../../data-M3/handoff/khanh-20261121/manual) · [Notebook gán nhãn của Ngọc](https://github.com/VincesPowder/hcmus-project-arxiv/blob/d1f2bdb/src/labeling/M3_manual_labeling.ipynb)

### Chấm lại chính test của nhóm mình

| Phạm vi | Q có reference đúng | Tổng reciprocal rank | MRR@5 theo Q&A |
|---|---:|---:|---:|
| Valid, manual + automatic | 140 | 140 | 1,000000 |
| Test manual | 44 | 43 | 0,977273 |
| Test automatic | 102 | 102 | 1,000000 |
| **Test gộp** | **146** | **145** | **0,993151** |

Baseline và LR đạt cùng điểm trên test nội bộ. Số **0,584677 = 145/248** trong manifest và ghi chú poster là theo quy ước trước đó, tính thêm 102 mục NO_MATCH. Ca test có đáp án bị trượt là `2606.18172 / Büyükçolaka`, reference đúng đứng 11/11 do 11 ứng viên có cùng vector feature. Split trong bản ngày 26/11 là split đã từng được chấm. Nên giữ lịch sử lần chạy, thêm phép chấm theo Q&A và khóa một test mới nếu nhóm dùng các ca đã biết để điều chỉnh. [Handoff mô hình](../../data-M3/handoff/khang-model/README.md) · [Ghi chú poster hiện tại](../poster/Khang-task.md)

### So hai bên trên cùng test công khai của nhóm bạn

Đầu vào của phép thử là toàn bộ BibTeX và toàn bộ ứng viên cùng bài từ Parquet của nhóm bạn. Chạy bộ làm sạch v2, 7 feature và LR đã khóa ngày 26/11 của nhóm mình, rồi đối chiếu top 5 với top 5 nhóm bạn đã xuất. Chấm cùng cặp có ground truth, cộng reciprocal rank trước khi chia cho Q. Bốn tập ID của nhóm bạn tách khỏi dải huấn luyện nhóm mình. Vì từng thành viên có thể dùng bản model khác nhau, cột nhóm bạn đo **predictions đã công bố**.

| Thành viên và bản xuất | Q test manual | Q test auto | Nhóm mình | Nhóm bạn |
|---|---:|---:|---:|---:|
| Khôi | 37 | 62 | 99/99 | 99/99 |
| Vinh | 0 | 43 | 43/43 | 43/43 |
| Ngọc | 0 | 24 | 23/24 | 24/24 |
| Tạo, bản công bố muộn hơn | 0 | 68 | 68/68 | 68/68 |
| **Gộp 4 bản trên** | **37** | **197** | **233/234 = 0,995726** | **234/234 = 1,000000** |

Q manual bằng 0 nghĩa là file predictions của bản đó không cung cấp đáp án cho bài manual. Notebook của Ngọc ghi nhận 21 cặp dương ở chính bài test đó. Vì vậy bảng gộp chấm được 5/8 bài test, nghiêng nhiều về nhãn tự động. Trong ca `2602.12922 / bai2025psfhs`, cleaner nhóm mình gặp dấu LaTeX chưa hỗ trợ khi đọc tên tác giả. Runner nguyên bản dừng tại đây. Script đối chiếu ghi lỗi, tiếp tục các entry độc lập và cho entry này 0 điểm. Trên 233 mục cả hai chấm được, cả hai đều đưa đáp án lên hạng 1. [Script tính lại theo từng bài](cham_cung_test.py)

**Bản khác của Tạo cho thấy vì sao cần giữ revision.** Cùng bài manual `2512.19910`, bản này chứa 20 cặp thật. Nhóm mình đạt 17/20 = **0,850**, predictions nhóm bạn đạt 16/20 = **0,800**, baseline nhóm mình đạt **0,867**. Đây là tổng reciprocal rank chia Q. Thay bản Tạo trong bảng trên bằng bản có manual, hai bên cùng đạt **250/254 = 0,984252**. Hai gói Tạo trùng range nên chỉ dùng một gói trong mỗi phép tính. Kết quả chưa đủ để chọn một kiến trúc thắng chung hoặc khẳng định LR tốt hơn baseline. [Bản Tạo có manual](https://huggingface.co/datasets/taotruong17/hcmus-introds-arxiv-24127534/tree/a8926502848fc5ce61f1a3abd5c99aa1c04d95e0) · [Bản Tạo muộn hơn](https://huggingface.co/datasets/taotruong17/ArXiv-LaTeX-Corpus-HCMUS/tree/bfe047b1e68e765134fd96c9cdea2d7474d1a8f2)

Ba nguồn còn lại của phép thử là [dataset Khôi](https://huggingface.co/datasets/Denver1106/2606.00734-2606.05733/tree/02aeb662b2563d30eb213a09c337a3c66f2ba73e), [dataset Vinh](https://huggingface.co/datasets/billie1710/ArXiv-LaTeX-Corpus-HCMUS/tree/9e239a0790e0d1cb7b46196d1ba1780713a3a227) và [dataset Ngọc](https://huggingface.co/datasets/gemus/24127465/tree/b746cd4ec2c03ff48753ee59085b486fbf4c8d74). Để tái lập từ gốc repo với môi trường M3 và thư viện `huggingface_hub`, chạy lệnh dưới đây trong PowerShell. Script mặc định dùng model handoff trong Git, đã chạy lại và cho cùng kết quả từng bài như model 26/11. Có thể truyền `--model` để đọc đúng file của ngày 26/11.

```powershell
python -m docs.doi-chieu.cham_cung_test --cache "$env:TEMP/arxiv-comparison-20261129" --download
```

## Chất lượng code, báo cáo và khả năng tái lập

| Phương diện | Nhóm mình | Nhóm bạn |
|---|---|---|
| Đọc và chạy | Có notebook theo milestone, hợp đồng dữ liệu, manifest/hash và kiểm khóa. README còn đoạn nói M3 pending bên cạnh hướng dẫn replay đã hoàn thành. Cần gắn ngày/snapshot cho phần lịch sử | README M2 mô tả CLI, input/output, trạng thái và thứ tự dedup dễ theo. Bảng ở đầu README thiếu M3. Các nhánh `predictions` và `main` khác nhau. Cell gán tay trong notebook của Ngọc chứa ký tự thừa trước `import sys` và lỗi cú pháp khi parse lại |
| Test thực chạy trong cùng môi trường Windows, Python 3.13 | 1.022 pass, 50 skip, **31 fail** với `python -m pytest -q tests` khi thêm thư mục xgboost cục bộ vào PYTHONPATH. Có fixture dùng đường dẫn macOS `/private/tmp`, giả định filesystem phân biệt hoa thường và lỗi kiểm Git trong subprocess | **168 pass, 1 skip** cùng lệnh trong repo nhóm bạn. Suite chạy sạch hơn trên máy này. Số test hai bên bao phủ các phạm vi khác nhau |
| Jupyter Book và đo lường | Có Book riêng, notebook sinh thống kê từ CSV/JSON thật, truy được số từng run đến kết quả riêng từng version | Có Book công khai. Bản nguồn M1 công bố bảng và ảnh tĩnh. Trang M2 có code dựng report, còn số liệu v5 được tìm thấy ở handoff và card. Khi gửi link nên bảo đảm người chấm đọc được đúng lần chạy |
| Dữ liệu nộp và poster | Đã kiểm 4 gói cục bộ, mỗi gói có 5.000 bài và 6 bảng. Xác minh được link công khai của Khang. Manifest READY theo quy ước nhóm dùng khi xuất. Ghi chú poster trong repo còn cần cập nhật mẫu số và quota | Có cả 4 range trên HF, song cần đồng bộ ground truth từ nhãn manual sang predictions. Card Ngọc khai báo một glob `data/*.parquet` trong khi file ở thư mục con. Card Vinh còn ô TODO trong bảng điểm |

Chưa có bằng chứng về file poster cuối đã nộp Moodle của hai nhóm trong phạm vi đối chiếu. Đề yêu cầu PPTX một trang A2 dọc, dataset công khai sáu bảng và Book M1–M2 có hình/bảng sinh lúc build. Q&A câu 5 xác nhận từng thành viên tự nộp link dataset. [Đề và quy cách nộp](https://hcmus-cs-ta.github.io/lab-book/intro-ds/statement/) · [Book nhóm mình](https://dangkhanh01.github.io/arXiv-report/) · [Book nhóm bạn](https://denver1106.github.io/hcmus-project-arxiv/) · [Dataset công khai của Khang](https://huggingface.co/datasets/Khang109/arxiv-reference-matching-khang)

## Nhóm mình nên cải thiện theo thứ tự nào?

1. **Hoàn thiện nhãn manual trước khi đổi model.** Rà theo cặp có đáp án và theo từng người. Gán thêm trên các bài đủ ứng viên có thể xác minh, thay bài quá ít cặp nếu cần. Giữ khóa và kết quả cũ cho lịch sử, khóa lại selection/labels trước khi huấn luyện và chấm bản mới. Khi nghiệm thu, in số cặp dương từng bài và số bài theo từng range.
2. **Sửa tiêu chí nghiệm thu và số trên poster.** Báo cả Q, tổng reciprocal rank và điểm theo Q&A. Tách manual, automatic, baseline và learned. Đối chiếu bốn gói HF với nhãn bằng khóa `(arxiv_id, citation_key)` để tránh có ground truth trong notebook nhưng thiếu trong bảng nộp.
3. **Ưu tiên hai lỗi M3 đã quan sát.** Tạo fixture từ `bai2025psfhs` cho dấu LaTeX trong tên tác giả. Với `Büyükçolaka`, kiểm tra dữ liệu BibTeX gốc bị khuyết trước khi thêm feature. Sau đó thử riêng feature năm, họ tác giả đầu và khoảng cách với ứng viên đứng thứ hai trên validation. Giữ feature nếu có cải thiện trên nhiều bài manual.
4. **Tăng độ phủ qua M1–M2.** Rà lại 131 version lỗi tải trước, rồi phân loại 717 bài bị loại vì citation chưa resolve, ưu tiên bài có thể cứu định nghĩa từ source đúng version. Công bố cả tỷ lệ version xử lý được và tỷ lệ qua điều kiện xuất. Đánh giá tác động bằng số bài được khôi phục, số citation nối đúng và tỷ lệ BibTeX thiếu tiêu đề.
5. **Làm cho người chấm chạy lại được.** Đưa link Book, bốn dataset và một bảng trạng thái M1–M3 lên đầu README. Sửa fixture phụ thuộc hệ điều hành. Khi so thời gian, chạy hai pipeline trên cùng mẫu nguồn, cùng CPU, cache lạnh, số worker và phạm vi đo rồi báo cả peak RAM.
