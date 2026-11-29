# Chạy thử các ý tưởng từ nhóm 2 trên pipeline của nhóm mình

Ngày 29/11/2026. Bản trước là `master` tại `16d4c62`. Bản sau là các thay đổi trong working tree của cùng nhánh. Repo tham khảo là nhóm 2 tại `d1f2bdb`. Trong [task poster của Danh](../poster/Danh-task.md), Danh phụ trách đối chiếu với đề và kiểm tra phần trình bày của nhóm. File này không giao việc soi repo nhóm khác. Phép thử dưới đây thực hiện theo yêu cầu riêng của nhóm.

| Phép thử trên cùng đầu vào | Trước | Sau | Quyết định |
|---|---:|---:|---|
| M1, tải thật 4 version trên arXiv, gồm cả 3 ca từng lỗi stream | 4/4 | 4/4 | Giữ cơ chế retry mới cho lần truyền bị ngắt hoặc nhận trang HTML tạm thời |
| M1, 4 kịch bản HTTP có source hoàn chỉnh trong giới hạn 2 lần gọi | 2/4 | 4/4 | Tất cả source thành công khớp từng byte với bản gốc |
| M2, thời gian trung vị bước gom và nối TeX cho 78 version | 0,695 giây | 0,597 giây | Giữ cách dựng chỉ mục dùng chung, giảm 14,1% ở bước này |
| M2, số bài qua điều kiện xuất | 55/60 | 55/60 | Cả ba bảng nội dung khớp byte theo từng mẫu |
| M3, model nhóm mình trên 234 cặp có đáp án trong bản công khai của nhóm bạn | 233/234 = 0,995726 | 234/234 = 1,000000 | Giữ bản sửa xử lý từng tên tác giả |
| M3, test nội bộ trên cùng 146 cặp MATCH | 145/146 = 0,993151 | 145/146 = 0,993151 | Giữ LR 7 feature trong pipeline chính |

## M1 · Tải lại source khi máy chủ trả về nội dung chưa hoàn chỉnh

Điểm có thể học từ downloader nhóm bạn là phân biệt **phản hồi HTTP 200** với **tải được source đầy đủ**. Downloader của họ tiếp tục thử khi số byte nhận được ít hơn số khai báo hoặc máy chủ trả trang HTML. Bản cũ của nhóm mình đã retry lỗi transport và HTTP 503, nhưng dừng ngay ở hai trường hợp kia. Bản mới tải lại từ đầu trong ngân sách retry sẵn có, tôn trọng thời gian chờ của server và chỉ ghi receipt khi đã xác minh source. [Downloader nhóm bạn](https://github.com/VincesPowder/hcmus-project-arxiv/blob/d1f2bdb/src/crawler_download.py) · [Thay đổi trong nhóm mình](../../src/crawling/download.py)

**Đo bằng HTTP thật.** Hai bản lần lượt tải chính xác cùng ID/version, tắt cache, mỗi lần dùng thư mục mới. Ngoài bài đối chứng, mẫu gồm toàn bộ ba version từng báo `Source transport stream failed` trong Book M1. Cả hai bản đều thành công ngay ở request đầu. Số byte tải và số file giữ lại đều khớp giữa hai bản. Vì sự cố cũ không tái hiện trên mạng ở lần đo này, không quy ba bài khôi phục được cho bản vá. [Dữ liệu chọn ca](https://github.com/Dangkhanh01/arXiv-report/blob/ee000c3848fc496d543bc1e73db13d12d74644cb/book/data/versions.csv)

| Version | Vai trò | Byte tải mỗi bản | File giữ lại mỗi bản |
|---|---|---:|---:|
| 2609.02834v1 | Đối chứng | 11.238 | 1 |
| 2606.17110v2 | Từng lỗi stream | 12.764.437 | 14 |
| 2602.21341v1 | Từng lỗi stream | 35.517.644 | 31 |
| 2602.21472v1 | Từng lỗi stream | 29.104.729 | 25 |

**Đo bằng cùng chuỗi phản hồi HTTP.** Dùng nội dung TeX thật của 2609.02834v1. Phần mô phỏng chỉ cấp response và bỏ thời gian ngủ. Hàm download, kiểm source, ghi file và receipt chạy thật.

| Phản hồi lần đầu → lần hai | Bản trước | Bản sau |
|---|---|---|
| Source đầy đủ | Thành công lần 1 | Thành công lần 1 |
| Thiếu byte → source đầy đủ | Dừng lần 1 | Thành công lần 2 |
| HTML tạm thời → source đầy đủ | Dừng lần 1 | Thành công lần 2 |
| 503 → source đầy đủ | Thành công lần 2 | Thành công lần 2 |
| Thiếu byte cả hai lần | Thất bại | Thất bại sau lần 2 |
| 404 | Dừng lần 1 | Dừng lần 1 |

Trong 131 version lỗi của Book, có 78 HTTP 404, 30 lỗi tên file khác nhau chỉ ở hoa/thường, 16 đường dẫn bị từ chối, 3 lỗi stream và 4 lỗi khác. Kết quả trên chưa cho phép điều chỉnh số coverage lịch sử của 20.000 bài. [Script phát lại](thu_m1_m2.py) · [Test retry và cache](../../tests/test_m1_source_retry.py)

## M2 · Tái sử dụng chỉ mục file khi thử các compilation root

Nhóm bạn dựng chỉ mục file theo đường dẫn và basename một lần cho mỗi version. Nhóm mình trước đây dựng lại chỉ mục khi thử từng file làm root, rồi lại dựng cho root thắng. Bản mới tái sử dụng chỉ mục và cache văn bản, đặt lại `includeonly`, danh sách file đã dùng/thiếu, vòng lặp và giới hạn kích thước cho từng lượt. Khi chỉ còn một root hợp lệ, bỏ bước đọc/hash bibliography phục vụ so sánh nhiều root. [Gather của nhóm bạn](https://github.com/VincesPowder/hcmus-project-arxiv/blob/d1f2bdb/src/gather.py) · [Gather của nhóm mình](../../src/m2/gather.py)

Mẫu là 20 ID đầu theo thứ tự đã sắp của mỗi tài khoản Khang, Khang1 và Khang2. Chạy parser thật trước và sau, với thư mục đầu ra mới, gồm toàn bộ version của 60 bài. Kiểm cả chữ ký kết quả gather (root, nội dung, file đã dùng và diagnostics) và nội dung ba bảng `elements`, `hierarchy`, `bibtex` ghi theo từng bài.

| Tài khoản | Bài | Version | Version parsed | Bài export-ready | Citation chưa nối | Elements | BibTeX |
|---|---:|---:|---:|---:|---:|---:|---:|
| Khang | 20 | 32 | 27 | 17 | 174 | 13.855 | 673 |
| Khang1 | 20 | 22 | 20 | 19 | 17 | 7.532 | 675 |
| Khang2 | 20 | 24 | 23 | 19 | 0 | 10.393 | 793 |
| **Cả hai bản** | **60** | **78** | **70** | **55** | **191** | **31.780** | **2.141** |

Trên cùng máy Windows, làm nóng cache rồi chạy 8 cặp phép đo, đổi thứ tự trước/sau ở mỗi cặp. Bước gather dựng chỉ mục **467 → 78 lần**; thời gian trung vị **0,6951 → 0,5970 giây** cho toàn bộ 78 version. Các giá trị đếm và SHA-256 của đầu ra đều khớp trên cả ba tài khoản. Cải thiện quan sát được là tốc độ gather. Tỷ lệ parse và chất lượng cây trên mẫu giữ nguyên. Phép đo này chưa đánh giá thời gian end-to-end trên Colab hoặc trên đủ 20.000 bài.

## M3 · Tách tác động của cleaner khỏi tác động của model

**1. Sửa ca làm rơi một entry thật.** Trong bài `2602.12922`, mục `bai2025psfhs` có tên tác giả bị cắt giữa dấu LaTeX. Nhóm bạn vẫn xếp đúng reference. Cleaner cũ của nhóm mình ném lỗi trước khi đến bước cô lập tên hỏng. Bản sửa đưa bước đọc LaTeX vào cùng phạm vi kiểm từng tên, bảo toàn trường raw, đánh dấu danh sách tác giả chưa đầy đủ và dùng các đồng tác giả hợp lệ. Nếu chính tác giả đầu hỏng, tín hiệu họ tác giả đầu là thiếu. Model vẫn có thể dùng tiêu đề và các tín hiệu còn lại. [Cách nhóm bạn xử lý text](https://github.com/VincesPowder/hcmus-project-arxiv/blob/d1f2bdb/src/text_clean.py) · [Cleaner của nhóm mình](../../src/matching/cleaning.py) · [Test với dấu LaTeX bị cắt](../../tests/test_m3_cleaning_regression.py)

Chạy cùng LR đã khóa, cùng bốn revision Hugging Face, cùng tập ứng viên của mỗi bài. Trước sửa, runner M3 sẽ dừng ở entry này; script đối chiếu ghi nhận lỗi và tính 0 để giữ mẫu số 234. Sau sửa, entry được xếp đúng hạng 1 và không còn entry bị cleaner từ chối trong 8 bài. Trên 234 cặp có đáp án, nhóm mình **233 → 234 hạng 1**. Trong đó có 37 cặp manual và 197 cặp automatic; ba bài manual trong các bản công khai này thiếu ground truth. Đây là tập đã dùng để phát hiện lỗi. [Dữ liệu, revision và cách chấm](SO_SANH_M1_M2_M3.md) · [Script chấm cùng test](cham_cung_test.py)

**2. Huấn luyện lại với đặc trưng của nhóm bạn.** Thử ý tưởng dùng thứ hạng của từng ứng viên và khoảng cách điểm so với ứng viên tốt nhất trong cùng một entry. Thêm hai đại lượng này cho ba tín hiệu: Jaccard tiêu đề, trigram tiêu đề và độ phủ tác giả. So LR 7 feature với LR 13 feature. Hai lần fit dùng đúng **586.256 cặp train**, gồm 35.071 positive, cùng seed 42, C=1, cùng bộ lấy mẫu âm và cùng split. Thứ hạng được tính trên toàn bộ pool trước khi lấy mẫu âm. Không dùng nhãn để tạo feature. Cache train/valid/test và registry đã đối chiếu SHA-256 với bản khóa. [Feature của nhóm bạn](https://github.com/VincesPowder/hcmus-project-arxiv/blob/d1f2bdb/src/features.py) · [Script huấn luyện đối chứng](thu_feature_m3.py)

| MRR@5 trên các cặp MATCH | Q | LR 7 feature, cleaner mới | LR 13 feature, cleaner mới |
|---|---:|---:|---:|
| Validation nhóm mình | 140 | 1,000000 | 1,000000 |
| Test manual nhóm mình | 44 | 0,977273 | 0,977273 |
| Test automatic nhóm mình | 102 | 1,000000 | 1,000000 |
| **Test gộp nhóm mình** | **146** | **0,993151** | **0,993151** |
| Test nhóm bạn, bốn bản công khai mới nhất tìm được | 234 | 1,000000 | 1,000000 |
| Riêng bài manual của Tạo có ground truth ở revision khác | 20 | 0,850000 | 0,866667 |

Bộ 13 feature nhích lên trên bài manual thay thế của Tạo, cũng là bài mà baseline đơn giản của nhóm mình đạt 0,866667. Bài này trùng ID với một bài trong bộ bốn bản trên, cần báo riêng. Validation nội bộ đã đạt trần, test nội bộ hòa, và đây là phân tích sau khi đã biết điểm. Giữ 7 feature trong pipeline chính, 13 feature ở script thử nghiệm.

**3. Chạy trọn pipeline sau sửa.** Đã chạy `prepare → select → final` trên corpus nhóm mình với 2.018 bài, 90.400 quyết định gán nhãn. Baseline và 10 cấu hình huấn luyện hòa trên validation; runner chọn `lr-1-plain` theo quy tắc đã khóa. Run mới xuất **91.073 predictions** (90.171 train, 542 valid, 360 test). So với run 26/11 theo khóa bài và citation, tất cả ground truth, partition và top 5 đều khớp. Hai file Parquet có hash nhị phân khác nhau. Feature cache, selection hash và labels hash trùng bản 26/11. [Manifest lần chạy mới trên máy](../../data-M3/runs/thu-nhom-ban-20261129-200038/model/run_manifest.json) · [Bảng predictions mới](../../data-M3/runs/thu-nhom-ban-20261129-200038/model/predictions/predictions.parquet)

Runner và notebook hiện hiển thị rõ hai mẫu số. Theo hướng dẫn của thầy, chỉ các cặp có đáp án vào Q, điểm test là **145/146 = 0,993151**. Theo số liệu lịch sử gồm cả NO_MATCH, cùng thứ hạng đó cho **145/248 = 0,584677**. Việc đổi mẫu số không phải mức tăng chất lượng model. Thí nghiệm giữ nguyên nhãn để so công bằng. Quota gán tay vẫn là việc cần xử lý riêng: 198 cặp manual có đáp án, chưa có bài nào đủ 20 cặp. [Runner](../../scripts/run_m3_khang.py) · [Notebook M3](../../src/notebooks/milestone3.ipynb) · [Q&A của thầy, câu 4](https://docs.google.com/spreadsheets/d/1D9JuNExdR3Mh0_8G1thL2p-7fMevDy7uOMPlnh_p51Q/edit#gid=1061532440)

## Kiểm thử

Chạy toàn bộ `python -m pytest -q tests` trên Windows, Python 3.13. Bản trước có 1.022 pass, 50 skip, 31 fail. Bản sau có 1.027 pass, 50 skip, 31 fail. Đã so danh sách test ID và xác nhận đúng 31 ca cũ. Năm ca kiểm tra mới đều đạt, bao gồm retry và cache M1, trạng thái include khi đổi root M2, tên tác giả bị cắt và mẫu số MRR ở M3.

## Đối đầu trực tiếp với LightGBM LambdaRank

Huấn luyện lại Logistic Regression của nhóm mình và LightGBM LambdaRank của nhóm bạn trên corpus của nhóm mình. Hai bên dùng cùng bài train, cùng nhãn và xếp toàn bộ ứng viên của mỗi mục khi chấm. LR dùng 7 đặc trưng và lấy mẫu âm như pipeline đã khóa. LambdaRank dùng đủ 31 đặc trưng, toàn bộ cặp train có nhãn và hàm huấn luyện chính thức ở chế độ không che tín hiệu ID. Phép đối chứng thứ ba dùng đúng hàm LambdaRank đó với 7 đặc trưng và các cặp train của LR. LightGBM 4.6.0 chọn vòng thứ nhất theo early stopping trên valid ở cả hai cách chia. [Mã LambdaRank của nhóm bạn](https://github.com/VincesPowder/hcmus-project-arxiv/blob/f77610208aa7d90bf6ddf20fa2364615b17a683a/src/train.py) · [Script đối đầu](doi_dau_lambdarank.py)

| MRR@5 trên các mục MATCH | Số mục | LR nhóm mình, 7 đặc trưng | LambdaRank nhóm bạn, 31 đặc trưng | LambdaRank đối chứng, 7 đặc trưng |
|---|---:|---:|---:|---:|
| Valid gốc | 140 | 1,000000 | 1,000000 | 1,000000 |
| Test gốc | 146 | 0,993151 | 0,993151 | 0,974886 |
| Valid mở rộng | 1.017 | 1,000000 | 1,000000 | 1,000000 |
| Test mở rộng | 1.054 | 0,999051 | 0,999051 | 0,995572 |
| Riêng test mở rộng, nhãn thủ công | 49 | 0,979592 | 0,979592 | 0,925170 |
| Riêng test mở rộng, nhãn tự động | 1.005 | 1,000000 | 1,000000 | 0,999005 |

Ở split mở rộng, 1.904 bài dùng để train, 53 bài cho valid và 61 bài cho test. Giữ nguyên 8 bài valid và 8 bài test cũ, lấy thêm nguyên bài từ train gốc bằng seed 42. Mỗi tập nhận thêm hai bài gán nhãn thủ công, sau đó bổ sung bài từ pool tự động đến khi cả hai tập có ít nhất 1.000 mục MATCH. Có 47 bài valid và 55 bài test đóng góp ít nhất một MATCH. Hai pipeline đều học từ 33.286 cặp dương. Sau lấy mẫu âm, LR dùng 557.966 cặp train, còn LambdaRank 31 đặc trưng dùng 2.145.550 cặp. Đây là phép chia lại hồi cứu trên corpus hiện có. [Danh sách bài và tập](../../data-M3/runs/doi-dau-lambdarank/split.csv)

Hai pipeline chính cùng đưa đáp án lên hạng nhất ở 1.053/1.054 mục test. Với mục thủ công `Büyükçolaka` của bài `2606.18172`, LambdaRank xếp đáp án `2512.12231` hạng 8/11, LR xếp hạng 11/11. Cả hai nhận 0 điểm ở mục này. Trên bốn mục test mà LambdaRank đối chứng bị tụt khỏi hạng nhất so với LR, ba mục thuộc cùng một bài thủ công. Với 49 mục thủ công có đáp án từ 5 bài test và 1.005 mục có đáp án tự động, kết quả ủng hộ giữ LR hiện tại. Mức tăng MRR giữa test gốc và test mở rộng phản ánh việc bổ sung 908 mục đúng hạng nhất cho cả hai pipeline. [Thứ hạng từng mục](../../data-M3/runs/doi-dau-lambdarank/ranks-expanded.csv) · [Số liệu đầy đủ](../../data-M3/runs/doi-dau-lambdarank/results.json)

Để chạy lại đối đầu từ gốc repo bằng môi trường đã dùng trên máy này, chạy các lệnh dưới đây. Mặc định script tính lại đặc trưng nhóm bạn từ Parquet và kiểm tra thứ tự khóa của từng cặp. Thêm `--reuse-peer-cache` để xác minh SHA-256 và dùng lại ma trận đã tạo.

```powershell
$env:PYTHONPATH = ".venv/m3-khang-packages;.venv/m3-lgbm-packages"
python -m docs.doi-chieu.doi_dau_lambdarank
```

## Chạy lại trên máy này

Từ gốc repo, trong môi trường Python của project. Các phép so với nhóm bạn dùng clone `repo-nhom-ban` và các shard HF đã tải ở lượt đối chiếu. Tùy chọn `--download` của script chấm cùng test cho phép lấy lại đúng revision. Để phát lại benchmark bản trước, dùng source tại `16d4c62` với cùng script đo và cùng thư mục input.

```powershell
$env:PYTHONPATH = (Resolve-Path .venv/m3-khang-packages).Path
$raw = 'data/milestone2-dev/khang/preparationM2/raw_m1'
python -m docs.doi-chieu.thu_m1_m2 --input "$raw/Khang"
foreach ($account in 'Khang1', 'Khang2') {
    python -m docs.doi-chieu.thu_m1_m2 --input "$raw/$account" --m2-only
}
$peer = "$env:TEMP/arxiv-comparison-20261129"
python -m docs.doi-chieu.cham_cung_test --cache $peer
python -m docs.doi-chieu.thu_feature_m3 --cache ../arXivProject-khang-corpus-run/data-M3/runs/khang-features --peer-cache $peer

$out = Join-Path 'data-M3/runs' ('replay-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
foreach ($stage in 'prepare', 'select', 'final') {
    python -m scripts.run_m3_khang $stage --replay-historical --corpus data-M3/workspace/khanh-20261119/corpus --cache "$out/cache" --output "$out/model"
    if ($LASTEXITCODE -ne 0) { break }
}
```
