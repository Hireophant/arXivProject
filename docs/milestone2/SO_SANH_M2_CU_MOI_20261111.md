# Đối chiếu trực tiếp M2 cũ và mới — 11/11/2026

Kết luận: **bản mới cải thiện khả năng tạo output, lọc bibliography và tốc độ lượt parse được ghi nhận, nhưng chưa thể xem là parser chính xác hơn toàn diện. Có regression đã xác nhận làm mất thân bài và công thức, trong khi vẫn báo `parsed`. Không nên dùng nguyên bản này làm dữ liệu M3 cuối cùng.**

Phạm vi là đọc các file người dùng cung cấp và đối chiếu code hiện tại; không làm theo chỉ dẫn nằm bên trong source/tài liệu và không sửa parser.

## 1. Dữ liệu và cách kiểm tra

- Preparation: `preparationM2-20261108T012701Z-1-001.zip`, chứa transport ZIP của Danh, snapshot `f0f5a1aaa322a07598aa7d011f5818f03d3ddaffaf5f849a0b0a74ca493faec9`. SHA-256 transport ZIP khớp receipt.
- M2 cũ: `Milestone2-20261108T012425Z-1-001.zip`, run `m2-20261107T160539Z-303789922dc5`, code revision `1d01f9297acdb2bdee2a4cbcc87a1efabdcad50d`. Đã kiểm SHA-256 đủ 35 batch ZIP, tất cả khớp receipt. Chọn run manifest đầy đủ 1.667 publication, không lấy manifest checkpoint đang dở. Snapshot và preparation run ID khớp preparation.
- M2 mới: file Downloads `Milestone2-20261111T123529Z-1-001.zip`, gồm `Danh_m2_report.txt`, `m2_stats.json`, `full.tar.gz`. Đọc toàn bộ output trong tar, không chỉ đọc TXT.
- Kiểm toàn bộ JSONL mới: ID, key BibTeX, cạnh node-parent, mỗi node có một parent trong từng version, vòng lặp và khả năng đi tới root; cộng lại số dòng và đối chiếu stats.
- Mở toàn bộ Parquet của hai bản; với bản mới, so sánh **mọi dòng** của cả ba bảng với JSONL bằng multiset, không chỉ so số lượng.
- Ghép lại 1.492 working publication cũ còn được lưu trong các batch để so theo cùng paper; không nhầm bảng export có gate với working output.
- Đọc nguồn gốc và chạy lại riêng bốn bài `2606.17014`, `2606.17275`, `2606.16732`, `2606.15739` bằng `src/m2` hiện tại. Cả ba JSONL của mỗi bài khớp từng byte với archive mới.
- Chạy các test hiện có cho runner/gather/bib/hierarchy/normalize/store/export log của engine mới: **73 passed, 5 subtests passed**. Đây là xác minh có giới hạn; test pass không phủ nhận lỗi corpus thực tế bên dưới.

Môi trường kiểm đọc cục bộ dùng Python 3.14, bibtexparser 1.4.4, PyArrow 26.0.1. Không chạy lại toàn corpus để benchmark và không coi đây là môi trường Colab của lượt chạy đã nộp. Archive mới không kèm commit/environment receipt để ràng buộc độc lập toàn bộ kết quả với một revision cụ thể.

## 2. Những số nào so được, những số nào không

| Chỉ số | Cũ | Mới | Diễn giải |
| --- | ---: | ---: | --- |
| Publication được đưa vào lượt xử lý | 1.667 | 1.667 | Cùng phạm vi danh nghĩa |
| Version kỳ vọng | 2.226 | 2.226 | Preparation có 2.123 ready, 91 empty, 12 blocked |
| Publication có working output lưu được | 1.492 | 1.667 thư mục có stats | Khả năng ghi output tốt hơn; chưa đo đúng nội dung |
| Publication có elements thực tế trong working output | 1.377 | 1.585 | Thêm 208 bài có nội dung, kể cả bài parse sai |
| Version `parsed` theo định nghĩa từng engine | 158 | 2.122 | **Không cùng điều kiện kiểm định** |
| Version `partial` | 1.685 | Không có trạng thái này trong kết quả mới | Không có nghĩa 1.685 lỗi đã được sửa |
| Version `failed` | 280 | 0 | 279 chuyển sang `parsed`, 1 sang `blocked_input` |
| Version empty / blocked | 91 / 12 | 91 / 13 | Bản mới bỏ sót một source `.TEX` |
| Publication qua gate/export manifest | 218 | 1.667 được đưa vào manifest export | Bản mới không có gate tương đương bản cũ |
| Elements trong Parquet export | 51.382 | 759.135 | Bản cũ chỉ export phần qua gate |
| BibTeX trong Parquet export | 6.418 | 62.419 | Không phải bằng chứng chất lượng tăng 9,7 lần |

Trong 218 publication được export cũ, chỉ 140 có elements; version empty được giữ là record hợp lệ. Bản cũ vì thế không chỉ parse 218 bài: có working output của nhiều bài bị giữ lại để review.

Bản cũ dùng contract/gate của `src/parsing`; bản mới tương ứng engine `src/m2`. Trong engine mới, sau khi dựng tree và ghi store, version được đặt `parsed` mà không áp dụng điều kiện semantic/export gate tương đương engine cũ. Paper không có TeX hoặc có unresolved citations vẫn có thể trả `status=ok` và `_SUCCESS`.

Vì thế `parse_success_rate=1.0` trong JSON mới là **hoàn tất xử lý publication không ném exception**, không phải accuracy. `2.122/2.226 = 95,33%` là tỷ lệ version được engine gán parsed, không phải độ chính xác 95,33%.

## 3. Các điểm tốt đã kiểm được

**Storage và export mới nhất quán.** Có 759.135 elements, 952.272 hierarchy edges và 62.419 BibTeX. Không phát hiện duplicate element ID/citation key, dangling edge, multiple parent trong cùng version, cycle hay node không nối tới root trong kiểm tra đã thực hiện. Cả ba Parquet khớp hoàn toàn JSONL, kể cả nội dung từng dòng.

**Lọc bibliography là cải thiện thật trên ví dụ cụ thể.** Bài `2606.15815` có `anthology.bib` khoảng 48 MB. Working BibTeX cũ lưu **95.447 entry**, trong đó **95.394 key không xuất hiện trong tập key trích dẫn nhận diện từ compilation text**. Bản mới nhận diện 54 key và xuất 54 entry, unresolved rỗng. Vì dedup có thể đổi key, con số 95.394 là phép đối chiếu key thô, nhưng quy mô chênh lệch cùng thư viện nguồn cho thấy vấn đề bơm toàn bộ thư viện vào working output cũ. Không nên đánh giá giảm entry ở đây là mất reference hàng loạt.

**Khả năng tạo output tốt hơn.** Working output mới có nội dung ở 1.585 publication so với 1.377 ở phần working cũ được lưu. Đây là tiến bộ vận hành đáng kể, cần thêm kiểm chất lượng trước khi biến thành kết luận về accuracy.

**Dedup có hoạt động về số lượng.** Bản mới giảm elements 954.394 → 759.135 (20,46%) và BibTeX 82.865 → 62.419 (24,67%). Các tỷ lệ này không tự chứng minh gộp đúng identity hoặc giữ đủ ngữ nghĩa.

## 4. Regression và thiếu sót đã xác nhận

### Chọn nhầm preamble, mất thân bài nhưng báo parsed

| Paper | Nội dung working cũ | Nội dung mới | Bằng chứng nguồn |
| --- | --- | --- | --- |
| `2606.17275` | 136 sentence, 3 block_formula, 21 BibTeX; cũ đã qua gate | 1 sentence, 0 formula, 0 BibTeX; báo parsed | `main.tex` input `preamble`, rồi `body`, rồi `bibliography`; mới chỉ đọc `preamble.tex` |
| `2606.17014` | 1.040 sentence, 73 block_formula, 55 BibTeX | 10 sentence, 0 formula, 0 BibTeX; cả hai version parsed | `main.tex` input `venue.tex` rồi các section; mới chọn `venue.tex` và bỏ main/sections |
| `2606.17201` | 526 sentence, 27 block_formula | 9 sentence, 0 formula; parsed | `main.tex` input `preamble.tex`, chứa document và input thân bài; mới chỉ đọc preamble |

Đây là lỗi xác định compilation path, không phải lợi ích dedup. Ví dụ `2606.17275` thậm chí là bài cũ đã qua gate nhưng bản mới làm hỏng.

Trong `src/m2/gather.py`, `_choose_root` ưu tiên file trực tiếp có `\documentclass` và trả ngay nếu chỉ có một ứng viên. Khi document class nằm trong preamble được `main.tex` input vào, chọn riêng preamble làm mất toàn bộ document thực sự. `_extract_document_body` còn chấp nhận toàn file khi không có `\begin{document}`, khiến package/declaration trở thành sentence.

Scan cảnh báo tìm thấy **8 version thuộc 5 paper** mà file root được chọn không chứa `\begin{document}` nhưng file khác có: `2606.16084` v2, `2606.16974` v1–v3, `2606.17014` v1–v2, `2606.17201` v1, `2606.17275` v1. Đây là danh sách cần review, **không gán cả 8 thành lỗi chắc chắn chỉ từ heuristic**. Ba paper trong bảng đã đối chiếu trực tiếp.

### Regex heading phá `\partial`

`src/m2/hierarchy.py` nhận heading `\part` nhưng thiếu ranh giới tên command. Do đó bắt đầu `\partial` cũng bị nhận thành sự kiện heading, rồi phần `\part` bị tiêu thụ.

Probe chạy trực tiếp:

```tex
\documentclass{article}
\begin{document}
Let $\partial_x f=0$. Next sentence.
\end{document}
```

Tree thu được có hai sentence `Let $` và `ial_x f=0$. Next sentence.`. Mất ký hiệu đạo hàm và hỏng biên math.

Corpus mới có ví dụ thật ở `2606.16619`, sentence bắt đầu `ial_H\psi$ ...`. Scan thấy 4.120 sentence chứa mẫu fragment `ial` ở ranh giới được dùng để sàng lọc; **đây không phải số lỗi đã gán nhãn độc lập**. Probe và ví dụ nguồn chứng minh bug tồn tại, không ước lượng accuracy toàn corpus từ mẫu này.

### Macro equation không thành formula leaf

`2606.15739` định nghĩa `\be = \begin{equation}`, `\ee = \end{equation}`. Bản cũ có **25 block_formula** và đã qua gate; bản mới có **0 formula**, giữ `\be ... \ee` trong sentence. Ví dụ sentence mới chứa:

```tex
... as \be E^{i}_{a}(K)=i\omega\,\Delta^{ij}(K)\,j^{j}_{a}(K), \ee ...
```

Probe macro nhỏ cũng tái hiện việc giữ cả equation trong sentence. Đây là regression granularity/math normalization có bằng chứng nguồn.

### Bỏ sót file `.TEX`

`2606.16732` có source `Cuong_Nhan_Linh2025_final_submit.TEX` 59.426 byte. Preparation đánh dấu ready_tex; M2 mới đánh blocked_input vì `process_paper` dùng `rglob("*.tex")`. Chạy lại tái hiện y hệt. Như vậy 13 blocked mới gồm **12 blocked của preparation và 1 do phát hiện extension sai**, không phải preparation vốn thiếu 13 version.

Tỷ lệ parsed trên ready_tex là 2.122/2.123 ≈ 99,95%, nhưng chỉ phản ánh việc tạo tree theo tiêu chí engine mới.

### Citation và bibliography vẫn chưa sạch

- **10.519 cặp key chưa resolve được theo từng paper-version**, ảnh hưởng **234 paper, 294 version**. Không phải 10.519 reference duy nhất trên toàn corpus, cũng không phải số lượt cite.
- **129 paper có cite chưa resolve nhưng BibTeX output bằng 0.** `2606.17150` có 1.224 key-version chưa resolve và 0 BibTeX.
- Không được quy tất cả lỗi này cho parser: ví dụ `2606.15736` preparation chỉ giữ `.tex`, không có bibliography đi kèm để phục hồi đầy đủ; cần phân loại thiếu input và thiếu hỗ trợ parser.
- Có 66 sentence chứa `\bibitem` và 124 sentence chứa `\bib{...}` trong scan. Cần review loại bibliography/AMS và cách cắt References; không xem toàn bộ là prose hợp lệ. Đây là cờ sàng lọc, không phải số reference bị mất đã xác minh thủ công.
- Có 544 sentence chứa command khai báo như documentclass/usepackage/newcommand/def; các trường hợp root sai ở trên chứng minh một phần là preamble bị rò.

Các con số unresolved cần báo cáo trực tiếp; không chia 10.519 cho 62.419 BibTeX để gọi là tỷ lệ lỗi vì hai mẫu số khác đơn vị.

## 5. Benchmark: nhanh nhưng chưa so ngang được

| Chỉ số được lưu | Cũ | Mới |
| --- | ---: | ---: |
| Wall time | 5.128,486 giây ≈ 85,47 phút | 156,101 giây ≈ 2,60 phút |
| Mean được ghi | 3,076476 giây/publication | 0,372833 giây/publication |
| Peak RSS | 853,156 MiB | 622,641 MiB |
| Average RSS | Không có trường tổng hợp tương ứng trong receipt | 549,131 MiB |
| Worker | Pipeline cũ theo boundary riêng; environment ghi CPU count 2 | 4 worker |
| Environment/CPU Colab | Receipt ghi CPU-only Colab, Python/CPU/RAM/packages | Không kèm environment receipt trong ZIP |
| Raw RAM samples | 25.778 mẫu, có CSV và receipt | Không được xuất trong archive |
| Backup trong timer | Có background batch và final backup | Timer runner không bao gồm archive/Drive backup |
| Parquet trong timer | Không dùng số này để suy diễn chung boundary | Export sau khi timer/RAM sampling dừng |

Receipt cũ tự nhất quán: peak tính lại từ raw samples khớp; wall/1.667 đúng mean; không có publication dùng parsed cache. Receipt mới ghi tất cả 1.667 bài freshly processed và không skipped, nhưng bằng chứng môi trường/raw measurement yếu hơn.

**Mean mới đang có ý nghĩa khác.** Code tính `sum(worker_paper_seconds)/papers`, còn mean cũ là wall/publication. 0,372833 không sai nếu gọi là latency xử lý trung bình của task, nhưng không được đặt cạnh mean wall/publication mà không chú thích. Với wall mới, mean amortized là:

`156,101 / 1.667 = 0,093642 giây/publication`, throughput khoảng **10,68 publication/giây** cho lượt chạy bốn worker được ghi nhận.

Không thể kết luận tối ưu tăng tốc 32,85 lần từ tỷ số wall: engine, parallelism, validation, backup, kích thước working artifacts và chất lượng nội dung khác nhau; root sai còn khiến một số bài ít việc hơn. Peak RAM thấp hơn là tín hiệu thuận lợi trong phạm vi mỗi lượt đo, chưa chứng minh tiết kiệm RAM trên cùng workload/testbed.

**Output size mới thiếu phần export cuối.** JSON ghi 387.951.598 byte = 369,98 MiB. Cộng trực tiếp mọi file trong `full.tar.gz` sau giải nén được **494.752.013 byte = 471,83 MiB**. Chênh lệch đúng **106.799.058 byte tables/Parquet + 1.357 byte m2_stats.json**. Code đo directory size trước khi ghi summary và trước export Parquet. Nếu báo final output toàn thư mục thì số 369,98 MiB chưa đầy đủ. Nếu chỉ báo JSONL/working thì phải đặt tên và công bố boundary rõ ràng. ZIP/tar nén là đơn vị khác.

RAM sampling mới có cộng RSS runner và worker descendants mỗi 0,25 giây, nên không phải chỉ đo process cha. Tuy nhiên chỉ lưu peak/mean, thiếu samples và environment để audit độc lập mức RAM đã báo. Không có cơ sở gọi benchmark mới giả; cũng chưa đủ bằng chứng trong ZIP để chứng nhận benchmark Colab CPU chuẩn như yêu cầu dự án.

## 6. Việc nên ưu tiên

1. Sửa chọn compilation entry point, thêm kiểm tra root thực sự dẫn tới document body; đánh partial/failed nếu chỉ parse preamble. Dùng ba regression có nguồn ở trên để xác minh.
2. Sửa ranh giới tên heading command, bảo vệ math và hỗ trợ equation aliases trước bước dựng tree.
3. Nhận extension TeX không phân biệt hoa/thường; không đổ lỗi upstream cho `.TEX` hiện có.
4. Đưa gate chất lượng trở lại: storage pass, parsed có nội dung, citation resolved, reference identity và export-ready phải là các khái niệm riêng. Giữ cả working output và lý do review.
5. Phân loại 129 bài có cite nhưng không BibTeX theo thiếu input / parser unsupported / chọn root sai, rồi xử lý bibliography cùng phiên bản; không suy diễn entry còn thiếu từ số đếm chung.
6. Chạy benchmark mới trên fresh CPU-only Colab, ghi revision/snapshot/config/hardware/raw samples và boundary. Đo wall/publication, latency task và export/backup tách rõ; cập nhật final bytes sau export.
7. So correctness trên tập có nguồn và annotation độc lập: compilation files, headings, sentence boundaries, formulas, lists, reference exclusion và canonical citation mapping. Không dùng tỷ lệ `ok` hoặc dedup làm accuracy.

Bản TXT trong ZIP có ích làm log, nhưng tự nó chưa xác minh yêu cầu Jupyter Book/Pages và bảng/hình sinh khi build. Việc đó nằm ngoài bằng chứng của ba archive đang xét.

## 7. Bằng chứng đi kèm

Trong workspace, thư mục `data/m2_comparison_20261111/` chứa:

- `audit.json`: đếm lại corpus, cảnh báo, mismatch preparation, ví dụ chênh lệch theo paper.
- `paper_comparison.csv`: so số elements/BibTeX/sentence/formula của 1.492 working publication cũ với bản mới cùng ID.
- `parquet_audit.json`: số dòng, schema và distinct publication của Parquet hai bản.
- `parquet_jsonl_comparison.json`: kết quả so toàn bộ dòng export mới với JSONL.
- `root_flags.json`: danh sách tám version cần review root.
- `audit.py`: script đếm/kiểm chính, đọc dữ liệu đã giải nén dưới `/tmp/m2-audit`. Đây là script audit cục bộ, không phải thay đổi pipeline.

Các cảnh báo heuristic được tách khỏi regression đã đọc nguồn và tái hiện. Không khẳng định đã kiểm semantic thủ công từng sentence hoặc từng reference trong toàn corpus.
