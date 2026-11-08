# Kết quả sửa M2 — 08/11/2026

> Báo cáo lịch sử của lượt kiểm tra trước khi hợp nhất upstream `05ed4cc`. Revision, số liệu và trạng thái commit/push bên dưới chỉ áp dụng tại thời điểm báo cáo. Kết quả tích hợp mới xem [KET_QUA_HOP_NHAT_20261108.md](KET_QUA_HOP_NHAT_20261108.md).

> Đây là kết quả của lượt sửa trước (346 bài). Bản hỗ trợ LaTeX/bibliography tiếp theo được ghi riêng trong `KET_QUA_HO_TRO_LATEX_BIBLIOGRAPHY_20261108.md`; dùng patch và số liệu được liên kết ở báo cáo mới.

## Code và phạm vi

Đã sửa trực tiếp trên nhánh `fix/m2-parser-quality-pilot`, base `a39cb1b2841925b1e7d689c63696b6c6fcb3f58c`. Thay đổi chưa commit/push. SHA-256 tổng hợp source parsing/preparation dùng kiểm tra: `c0faa62967b37b7b0296997688b95b6ef2411a5b07dca5b8e037cb0914350292`. Không sửa dữ liệu ZIP, M1, whitelist .tex/.bib, schema bảng hoặc điều kiện export-ready. Không gọi API để bù dữ liệu thiếu.

## Kết quả đo lại

| Chỉ số | ZIP cũ 1d01f92 | Pilot a39cb1b | Sau sửa local |
|---|---:|---:|---:|
| Publication | 1667 | 1667 | 1667 |
| Đạt gate bàn giao | 218 | 284 | 346 |
| Tỷ lệ đạt gate | 13,08% | 17,04% | 20.76% |
| Có output / qua storage gate | 1492 đã lưu | 1494 qua gate | 1631 qua gate |
| Bị storage validator từ chối | 175 | 173 | 36 |
| Bài đạt có ít nhất một version TeX | 140 | 206 | 268 |
| Bài đạt chỉ empty_no_tex | 78 | 78 | 78 |

Tăng 62 bài đạt so với pilot, tăng 128 so với ZIP cũ; không có bài đạt của pilot bị hồi quy. 137 bài nữa qua storage gate so với pilot, dù nhiều bài vẫn partial và chưa được M3 nhận. Không đồng nhất working output với Parquet handoff.

Các phép kiểm tra toàn corpus là parse + finalize + storage validation, không ghi/upload toàn bộ corpus hoặc benchmark lại Colab. Đã kiểm đủ 1667 ID, 2226 version với cùng dữ liệu và không có review file. Phần đầu kiểm tuần tự, phần sau dùng hai worker Python local để giảm thời gian; không dùng AI sub-agent. Có 487 bài được kiểm trùng giữa các tiến trình, mọi revision, state, diagnostics và gate đều khớp. SHA source không thay đổi trong các worker hoàn tất và khớp bản sửa hiện tại. Tiến trình tuần tự được dừng sau khi đã đủ coverage, không tính một bài chạy dở vào số liệu.

## Các sửa đã triển khai

### Gathering và bibliography paths

`src/parsing/gather.py`:

- Thử đuôi .tex cho basename có dấu chấm, ví dụ sections/00.abstract.
- Dùng inventory filename thực, cho kết quả nhất quán trên macOS và Linux.
- Ưu tiên tên/path chính xác; chỉ fallback hoa/thường khi có đúng một file khớp. Có warning SOURCE_PATH_CASE_FALLBACK, không đổi tên/raw bytes và không chọn basename khác.
- Dùng cùng resolver cho bibliography và include; vẫn kiểm root containment, không theo đường dẫn ngoài source hoặc macro path chưa giải được.
- Inventory dùng lại trong một lượt expand, tránh quét file cho từng include.
- Tìm root cả .tex và .TEX. Chỉ loại drawing root có documentclass standalone/tikz khi có document candidate khác; main/supplement độc lập hoặc ambiguity còn lại vẫn phải review.

### Hierarchy/list và normalization

`hierarchy.py`, `khang_lex.py`, `normalize.py`:

- Giữ và dựng lại list label/ref/start tĩnh trong parent content thay vì làm mất header rồi fail D3. Nested list, raw spans và item order được giữ.
- Không tự chấp nhận resume/series giữa các list, start không hợp lệ hoặc command chưa hiểu trong label. D3 chống mất nội dung vẫn hoạt động.
- Nhận diện arity của definecolor/setlength/addtolength và layout FloatBarrier, font switches; không biến tên màu/độ dài thành prose.
- Không tạo thêm bibliography fallback range khi nó chồng vào thebibliography đã nhận diện. Sửa ca Duplicate occurrence IDs thực tế do đọc cùng 87 bibitem hai lần.

### Reference identity

`reference_dedup.py`:

- Merge khi raw bibliography và các field đã parse giống hệt, kể cả author chứa others. Không merge nếu kết quả parse mâu thuẫn.
- Nhận diện explicit arXiv ID từ URL/DOI/journal với kiểm boundary; không nhận domain giả như notarxiv.org. Giữ riêng nếu title/year/DOI xung đột hoặc cluster bridge nhiều DOI.
- Chuẩn hóa cách viết tên cá nhân dạng Last, First và First Last để đối chiếu signature.
- Quyết định merge có rule và evidence; human keep_separate vẫn có hiệu lực. Không merge theo citation key hoặc title đơn lẻ.

### Macro trong body: chỉ nhận khi có bằng chứng scope an toàn

`khang_macros.py`, `hierarchy.py`:

- Chỉ chấp nhận new/provide inline declaration duy nhất ở cấp document, trước mọi lần dùng; không nằm trong group, environment khác hoặc conditional; body không thêm cấu trúc/command chưa hiểu.
- Bổ sung arity/body đã chứng minh vào context của publication để lexer đọc đúng đối số. Giữ macro và source provenance, có MACRO_PRESERVED warning theo chính sách inline đã có.
- Tái định nghĩa, dùng trước định nghĩa, macro có scope và cấu trúc động vẫn error. Không hạ toàn bộ body declarations thành warning.

### Test notebook cũ

- Cập nhật mock clone theo REPOSITORY_BRANCH cấu hình, không hardcode master.
- Cập nhật assertion theo log handoff hiện tại và import read_publication trực tiếp trong helper kiểm notebook; không phụ thuộc import ngẫu nhiên trong cell.
- Thêm regression về path safety, ambiguity, identity conflict, domain giả, list label/counter, scope macro, bibliography overlap, uppercase extension và storage round-trip.

## Lỗi còn lại

Đếm publication có mã lỗi, các nhóm chồng lấp:

| Mã | Pilot | Sau sửa |
|---|---:|---:|
| UNSUPPORTED_CONTENT | 1219 | 1182 |
| REFERENCE_IDENTITY_REVIEW | 504 | 300 |
| INVALID_STRUCTURE | 161 | 24 |
| INVALID_SCHEMA | 12 | 12 |
| ROOT_UNRESOLVED | 43 | 37 |
| INCLUDE_MISSING | 26 | 11 |
| BIBLIOGRAPHY_MISSING | 150 | 144 |
| CITATION_UNRESOLVED | 251 | 249 |
| KEY_CONFLICT | 89 | 75 |
| BIB_ENTRY_UNPARSED | 7 | 7 |
| PARSE_FATAL | 2 | 1 |
| SOURCE_MISSING_OR_INVALID | 10 | 10 |

Bản sửa này chưa giải quyết mọi cú pháp TeX. Nút thắt còn lớn là acronym/unit commands, macro hoặc math alias chưa được chứng minh, command/environment động; cần thêm grammar/rule theo từng họ có regression, không chỉ bỏ tên command khỏi error. Bibliography thiếu thật không thể tạo lại từ corpus hiện có. Root còn nhiều document độc lập cần lựa chọn có review. 12 bài còn INVALID_SCHEMA chủ yếu cần xử lý heading/title/element rỗng có ngữ nghĩa rõ trước khi cho xuất; không tự xóa node khó để hợp schema. PARSE_FATAL còn lại là source không có document environment được nhận diện.

M1 chỉ giữ .tex/.bib đúng đề; không mở rộng sang bbl/sty/cls trong lần sửa này. 12 version blocked từ M1 vẫn được giữ trong coverage.

## Kiểm chứng

- 301 tests M2 đạt, gồm adverse cases chống gộp nhầm và chống mất nội dung.
- `git diff --check` đạt.
- Đã tạo patch và kiểm `git apply --reverse --check` trên working tree hiện tại.
- Source thật: 2606.16408 hết INCLUDE_MISSING; 2606.15820 hết duplicate-occurrence fatal; 2606.16732 nhận root .TEX; 2606.15745 từ cấu trúc invalid sang working partial hợp lệ. Không khẳng định các bài đó hết mọi lỗi.
- Pipeline thật trên 20 bài đầu snapshot: ghi và đọc lại đủ 20 working publication; 7 bài vào Parquet. Đọc lại mọi bảng Parquet và đối chiếu số dòng manifest: {'bibtex': 196, 'elements': 1615, 'hierarchy': 1627, 'papers': 7, 'references': 62}. Backup kiểm bằng thư mục local, chưa kiểm upload Drive thật.

Lệnh tests local đã dùng (venv kiểm chứng có pyarrow 22.0.0; TMPDIR canonical tránh /var symlink trên macOS):

```sh
TMPDIR=/private/tmp data/m2_verify_env/bin/python -m unittest discover -s tests -p 'test_m2_*.py'
```

## Artifact và cách dùng trên Colab

- `data/m2_quality_fix_20261108.patch`: thay đổi source/tests so với pilot a39cb1b, gồm file tests mới.
- `data/m2_reaudit_20261108/comparison_fixed.csv`: đủ 1667 bài, so sánh ZIP/pilot/patched, mã lỗi và storage.
- `data/m2_reaudit_20261108/fixed_summary.json`, `fixed_complete.jsonl`: kết quả hợp nhất.
- `data/m2_reaudit_20261108/real_smoke.json`, `real_regressions_fixed.json`: smoke và các ca source thật.

Code mới hiện ở local, chưa có trên remote GitHub. Notebook clone remote sẽ chưa nhận bản sửa nếu chưa chuyển source/patch sang Colab. Với checkout pilot đúng base, upload patch rồi chạy git apply --check trước git apply. Nếu checkout có sửa khác và patch không khớp, cần tích hợp diff, không reset/xóa công việc của nhóm. Khởi động lại kernel/import sau đổi source, chạy M2 mới để signature source hash có hiệu lực. Không chỉ chạy lại cell xuất tables của run cũ; các ZIP cũ vẫn phản ánh revision cũ.
