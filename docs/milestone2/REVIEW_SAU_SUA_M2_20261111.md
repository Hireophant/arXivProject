# Review code M2 sau sửa — 11/11/2026

Kết luận: các lỗi chính về chọn preamble, `\partial`, equation aliases đơn giản và extension `.TEX` đã được cải thiện trên nguồn thật. Tuy nhiên còn các lỗi quan trọng về cache, macro expansion và gate export; chưa nên chốt dữ liệu hoặc benchmark cuối.

Đây là review code đang sửa trong working tree, không phải review commit đã push. Không thay đổi parser trong lượt kiểm tra này.

## Kiểm chứng đã thực hiện

- Đọc diff của gather/hierarchy/bib/runner/store/export log, file macros mới và regression tests mới.
- Test suite liên quan: **84 passed, 5 subtests passed**. Lượt đầu có một test RAM bị sandbox macOS chặn đọc danh sách process; chạy lại với quyền đọc process đã qua. Không coi lỗi sandbox là lỗi thuật toán parser.
- Chạy lại **9 publication / 14 version** từ preparation thật vào output mới, force=True.
- Chạy probe độc lập cho resume output cũ, export publication không đạt gate, root mơ hồ, unmatched macro và macro redefinition.
- Chạy CLI một paper có export Parquet để kiểm metric. Không benchmark lại toàn corpus, không gọi lượt local này là benchmark Colab.

| Paper | Kết quả sau sửa |
| --- | --- |
| 2606.17275 | Chọn main.tex; 139 sentence, 3 formula, 21 BibTeX; parsed/export-ready |
| 2606.17014 | Cả hai version chọn main.tex; 1.092 sentence, 73 formula; 31 BibTeX; parsed/export-ready |
| 2606.17201 | Chọn main.tex; 521 sentence, 28 formula; partial vì 13 unresolved citation key-version; không export-ready |
| 2606.15739 | 25 formula đã trở lại; parsed/export-ready |
| 2606.16732 | Nhận file .TEX; 39 formula, 31 BibTeX; parsed/export-ready |
| 2606.16619 | parsed/export-ready; test nhỏ xác nhận giữ nguyên \partial |
| 2606.16974 | Cả ba version chọn main.tex; v3 partial; không export-ready |
| 2606.16084 | Có nội dung cả ba version; parsed/export-ready |
| 2606.15815 | Vẫn lọc còn 54 BibTeX; parsed/export-ready |

Các số lượng khác bản cũ không tự động là lỗi; cần dùng nội dung nguồn làm chuẩn. Không suy ra accuracy toàn corpus từ 9 publication này.

## Findings cần sửa

### [P1] Cache cũ vẫn được chấp nhận, khiến code sửa rồi nhưng output không sửa

Vị trí: `src/m2/run_m2.py:28`, `src/m2/run_m2.py:349`.

`PARSER_SCHEMA_VERSION` vẫn bằng 4. Resume chỉ kiểm version này và có dict version_status. Output bản 11/11 trước sửa cũng schema 4 nên tiếp tục được skip.

Tái hiện: copy thư mục output cũ của 2606.17275, gọi process_paper với force mặc định False. Kết quả **skipped**, vẫn có **2 elements** (root + một sentence preamble), không phục hồi thân bài. Trong khi force=True vào output mới tạo 152 elements gồm 139 sentence và nội dung đúng compilation path.

Cần tăng revision/schema dùng cho invalidation, hoặc cache signature gồm parser/normalization/config/input fingerprint. Khi cache cũ không có các trường/gate mới phải invalidate/migrate. Dùng --force hoặc output mới là cách tránh tạm thời, không thay việc sửa resume.

### [P1] Macro expansion dùng vị trí cũ trên chuỗi đã thay đổi và không tôn trọng redefinition/scope

Vị trí: `src/m2/macros.py:127`, `src/m2/macros.py:217`.

Module khám phá alias trên toàn document, không cập nhật trạng thái macro theo thứ tự/scope; redefinition thành macro không phải math không vô hiệu alias cũ. Sau mỗi phép thay, độ dài result thay đổi nhưng decl_spans vẫn là offset của chuỗi trước đó. Vì vậy có thể thay nhầm command bên trong declaration và bỏ sót lời gọi thật.

Probe:

```tex
\documentclass{article}
\newcommand{\be}{\begin{equation}}
\newcommand{\ee}{\end{equation}}
\begin{document}
\be x=1 \ee
\renewcommand{\be}{B}
\renewcommand{\ee}{E}
Text \be and \ee.
\end{document}
```

Output expansion hiện có cả:

```tex
\begin{equation} x=1 \ee
\renewcommand{\end{equation}}{E}
Text \begin{equation} and \end{equation}.
```

Diagnostics rỗng. Đây là corruption đã tái hiện, không chỉ thiếu hỗ trợ macro phức tạp.

Cần một lượt quét token theo thứ tự nguồn với scope/definitions; không mở rộng bên trong declaration hay verbatim; cập nhật redefinition/providecommand đúng ngữ nghĩa. Nếu vẫn dùng edits/offset, áp edits trên cùng chuỗi nguồn và theo thứ tự ngược, không dùng offset cũ cho result đã biến đổi. Trường hợp không chứng minh được phải giữ nguyên và phát diagnostic ảnh hưởng gate.

### [P1] Gate mới chưa chặn root mơ hồ và equation alias chưa khép

Vị trí: `src/m2/run_m2.py:485`.

`has_gather_issues` chỉ xét missing_files/cyclic_includes, bỏ diagnostics từ chọn root và macro expansion.

Hai probe đã tái hiện:

- Có main.tex và other.tex là hai document độc lập: diagnostic `multiple_root_candidates`, nhưng version vẫn parsed và export_ready=True.
- Có opener \be mà không có closer xác minh được: diagnostic `unmatched_math_opener`, nhưng version vẫn parsed và export_ready=True nếu có một câu text.

Cần diagnostic có code/severity rõ ràng; vấn đề root chưa giải quyết và math không chứng minh được phải ảnh hưởng validation/export readiness. Không chặn mọi cảnh báo vô hại một cách máy móc. Khi semantic_count=0, cần giữ gather/macro diagnostic trước khi continue; hiện nhánh đó làm mất bằng chứng nguyên nhân trong stats.

### [P1] Parquet export vẫn đưa publication không export-ready vào bảng handoff

Vị trí: `src/m2/run_m2.py:593`.

Đã tạo `_EXPORT_READY`, nhưng exporter vẫn chọn mọi thư mục có `_SUCCESS`. Trường publications_export_ready trong manifest chỉ đếm, không lọc.

Probe publication có `\cite{missing}`: export_ready=False nhưng `publications_included=1`, Parquet vẫn chứa 2 elements và 1 hierarchy edge. Người dùng M3 có thể lấy nhầm partial output dù đã có gate.

Cần tách rõ export working (cho audit, có trạng thái đi kèm) và export handoff đã qua gate. Bảng handoff chỉ nhận các publication đủ điều kiện; manifest ghi excluded IDs/reasons và trạng thái từng version. Nếu chủ ý xuất cả working output, cần dùng tên/API/manifest thể hiện rõ điều đó, không gọi nó là bảng verified cho M3.

### [P2] Benchmark còn đo thiếu và có nhãn full-corpus sai khi --limit

Vị trí: `src/m2/run_m2.py:735`, `src/m2/run_m2.py:847`.

- Timer và RAM sampler dừng trước export Parquet; receipt chưa công bố boundary này. Nếu gọi end-to-end gồm xuất tables thì phải kéo measurement tới sau export hoặc tách parse/export metrics rõ.
- Đo bytes trước khi ghi benchmark_receipt.json và m2_stats.json. Smoke thực tế ghi **413.111 byte** nhưng directory cuối có **415.941 byte**. Chênh **2.830 byte**, đúng bằng receipt 939 + summary 1.891. Lỗi thiếu Parquet lớn đã sửa, nhưng số "total" vẫn chưa là tổng cuối.
- Chạy `--limit 1` vẫn ghi `complete_corpus_run=true`, trong khi preparation có 1.667 publication. Đây chỉ là hoàn tất selection, không phải full corpus.
- Khi resume giữ benchmark cũ, summary có thể dùng wall/peak cũ còn raw samples và receipt bị ghi đè bằng lượt mới; cần run ID liên kết các artifact của cùng lượt đo.
- Receipt chưa có input snapshot và boundary; chỉ ghi HEAD không ghi dirty state/source hash nên không mô tả đúng code working tree hiện tại. `is_colab` dựa vào tồn tại /content chưa đủ chứng minh CPU-only Colab.

Cần công bố inventory/boundary cho final bytes (có thể chủ động loại self-report nhưng phải đặt tên đúng), phân biệt selected-run/full-corpus, giữ receipt/raw samples theo run ID, và ghi input/code/environment evidence đầy đủ.

## Giới hạn của lần review

Chưa chạy lại full corpus, chưa xác minh toàn bộ bibliography identity, chưa xác minh Colab/Drive và Jupyter Book. Bằng chứng test và probe không cho phép khẳng định toàn bộ corpus đã sạch. Các file mới macros.py/test regression hiện còn untracked trong working tree; cần đưa đầy đủ source vào revision dùng trên Colab khi phát hành bản sửa.

Evidence số đếm mẫu được lưu ở `data/m2_comparison_20261111/review_after_fixes.json`. Probe cục bộ nằm ở `/tmp/m2-audit/review_probes.py`; output mẫu ở `/tmp/m2-audit/review-current`, smoke metric ở `/tmp/m2-audit/review-metrics`.
