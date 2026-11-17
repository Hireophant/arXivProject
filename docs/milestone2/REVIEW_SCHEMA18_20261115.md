# Kiểm tra độc lập Schema18 — 2026-11-15

Kết luận: có cải thiện thật trên corpus, nhưng **chưa đạt toàn bộ yêu cầu**. Năm nhóm lỗi được tái hiện bằng input tối giản bên dưới; phép so sánh hiệu năng trong báo cáo sửa lỗi dùng sai baseline. Không gán các lỗi fixture này cho bài thật chưa có bằng chứng.

## Phạm vi và kết quả corpus

- Nhánh được kiểm tra: `Danh-test-M2`, HEAD `ddb9bf1f7fce38cc5344b48a77861fce9bc06a40`, với thay đổi Schema18 chưa commit. Không sửa source sản phẩm trong lần review này.
- Đã đọc attachment và báo cáo `BAO_CAO_SUA_LOI_M2_268_BAI_SCHEMA18_20261115.md` của lần sửa; các tuyên bố trong báo cáo được coi là đối tượng cần kiểm chứng.
- Baseline thực: source Schema17 tại `/private/tmp/m2_baseline_repo`, chạy với **cwd là chính baseline repo**. Xác nhận 1.667 stats đều schema17. Bản hiện tại: 1.667 stats đều schema18.
- Cùng input `data/m2_stage_audit_20261108/restaged-raw`, giữ manifest 2.226 versions; hai lần chạy fresh `--workers 8 --force --parquet`. Log được giữ trong thư mục evidence. Các lần này phục vụ đối chiếu tính đúng; không dùng thời gian của chúng làm benchmark cặp vì có công việc kiểm thử chạy đồng thời.

| Chỉ số | Schema17 thật | Schema18 hiện tại |
|---|---:|---:|
| Bài | 1.667 | 1.667 |
| Versions | 2.226 | 2.226 |
| Export ready | 1.399 | 1.463 |
| Versions parsed | 1.803 | 1.875 |
| Versions partial | 319 | 247 |
| Versions blocked input | 12 | 12 |
| Versions failed | 1 | 1 |
| Bài chưa export ready | 268 | 204 |

Đối chiếu 5.001 artifact JSONL (elements/hierarchy/bibtex):

- Không bài nào trong 1.399 bài ready cũ mất trạng thái ready.
- Cả 63 bài M2 content/gate đã xác nhận trong inventory đều ready. Thêm `2606-16300` thành ready; tổng tăng 64.
- Các key case đã kiểm tra không còn unresolved; `2606-16164` không còn entry giả `#1`.
- `2606-15889` ghi nhận đúng missing include `paper/main_final_body_arxiv.inc`; thiếu source này vẫn là vấn đề dữ liệu, không yêu cầu M2 tạo nội dung thay thế.
- 62 artifact thay đổi trên toàn corpus. Có 5 artifact thuộc 3 bài ready cũ thay đổi: `2606-15980/bibtex`, cả 3 artifact của `2606-16372`, `2606-16937/bibtex`. **Không được mô tả tất cả artifact của 1.399 bài cũ là bất biến.** Diff đầy đủ được lưu; khác biệt tự nó chưa đủ chứng minh là lỗi. Ví dụ `2606-16937` bỏ entry giả `#1`.
- Không mất trường có giá trị thành rỗng khi đối chiếu bib entry cùng exact key. Kiểm tra này không phải chứng minh mọi metadata đều đúng về ngữ nghĩa.
- Count/bytes/SHA256 của cả hai bộ artifact khớp stats; không có hierarchy edge trỏ đến element thiếu ở Schema18.
- Cả 5.001 artifact Schema18 chạy độc lập khớp byte với `/private/tmp/m2_full_corpus_schema18` của lần sửa.
- Parquet khớp **multiset nội dung từng row** với JSONL của các bài ready: elements 671.290, hierarchy 835.177, bibtex 59.404; không thiếu/thừa row.

Full suite khi khôi phục đường dẫn fixture corpus: **777 passed, 4 skipped, 163 subtests passed**. Bốn test skip vì thiếu snapshot baseline lịch sử Schema6/7/10/15. Pass suite hiện tại không phủ các lỗi tái hiện dưới đây.

## Các lỗi có bằng chứng tái hiện

Evidence chung: `data/m2_schema18_independent_review_20261115/probe_body.py`, `schema17_probes.json`, `schema18_probes.json`. Các input do người review tự tạo, dùng cùng API trên hai source thực; không sửa input của corpus. `case_parent` và declaration dùng API bibliography; collision/Biber chạy `process_paper`; root dùng `gather.flatten`.

### S18-01 — Đổi ID parent làm mất metadata kế thừa (regression)

Vị trí: `src/m2/bib.py:1410` (`resolve_bibtex_case_aliases`), áp dụng tại `:1493`.

Input `.bib`:

```bibtex
@article{Parent,title={Parent},journal={Inherited Journal},year={2020}}
@inproceedings{child,title={Child},crossref={Parent}}
```

Document dùng `\bibliographystyle{plain}`, cite `PARENT,child`. Schema17 chưa resolve citation PARENT nhưng entry child có journal `Inherited Journal`, year `2020`. Schema18 resolve PARENT, đồng thời child mất cả journal và year (đều null).

Nguyên nhân xác định: đổi header ID Parent thành PARENT nhưng để nguyên `crossref={Parent}`, khiến lookup kế thừa không còn khớp.

Hướng sửa: giữ danh tính record gốc, quản lý alias citation riêng, hoặc cập nhật nhất quán quan hệ parent nếu phải đổi ID. Không chỉ sửa riêng example crossref: kiểm thử cả xdata, parent qua nhiều file, exact match và Biber. Thêm assert child giữ đủ metadata trước/sau.

### S18-02 — Collision giữa hai file .bib bị tự chọn thành ready (regression)

Vị trí: `src/m2/bib.py:1410–1459`, vòng lặp gọi resolver riêng từng file tại `:1490–1495`.

Input: a.bib có `gqa` title `First Paper`; b.bib có `Gqa` title `Different Paper`; document cite `GQA`, bibliography `{a,b}`.

- Schema17: partial, export_ready=false, unresolved=1.
- Schema18: parsed, export_ready=true, xuất GQA với title `First Paper`, unresolved=0.

Hai ứng viên khác nhau cùng casefold nhưng resolver xét uniqueness riêng từng file, nên tự chọn một record theo thứ tự file. Đây vi phạm trực tiếp điều kiện alias chỉ được dùng khi duy nhất trong toàn scope bibliography.

Hướng sửa: xây chỉ mục exact/casefold trên toàn tập library thực sự thuộc version/root; exact match ưu tiên, chỉ alias khi duy nhất toàn scope. Giữ collision ở review, kiểm thử đảo thứ tự hai file và exact key tồn tại ở file sau.

### S18-03 — Nhận diện nhầm Biber và áp alias không phân biệt hoa thường (regression)

Vị trí: `src/m2/bib.py:1389` (`is_bibtex_compatible_backend`).

Input document:

```tex
\documentclass{article}
\RequirePackage[backend=biber]{biblatex}
\newcommand{\unused}{\bibliographystyle{plain}}
\addbibresource{refs.bib}
\begin{document}\cite{LowerKey}.\printbibliography\end{document}
```

Library chỉ có key `lowerkey`.

- Schema17: unresolved=1, partial, không ready.
- Schema18: tự resolve thành LowerKey, parsed, ready.

Regex chỉ xét `\usepackage{biblatex}` nên bỏ qua RequirePackage explicit backend=biber; sau đó coi bibliographystyle trong **macro chưa được gọi** là bằng chứng backend BibTeX. Quy tắc case của Biber bị thay đổi.

Hướng sửa: nhận diện khai báo package/backend hợp lệ trong context đang hoạt động, hỗ trợ RequirePackage và danh sách package; không dùng lệnh trong declaration chưa được thực thi làm bằng chứng. Explicit Biber phải giữ exact key. Thêm test cả hai dạng package và inactive declarations.

### S18-04 — Mask declaration theo dòng vừa xóa bibitem thật vừa lọt bibitem giả

Vị trí: `src/m2/bib.py:919–923`.

Trường hợp A, regression:

```tex
\begin{thebibliography}{9}\newcommand{\noop}{}\bibitem{keep}Doe. Kept reference. 2020.\end{thebibliography}
```

Schema17 trả key keep; Schema18 trả danh sách rỗng. Mask từ newcommand đến hết dòng nuốt cả bibitem thật nằm sau declaration.

Trường hợp B, lỗi còn tồn tại ở cả hai phiên bản:

```tex
\begin{thebibliography}{9}
\newcommand{\unused}{
\bibitem{fake}Fake reference. 2020.
}
\bibitem{keep}Kept reference. 2021.
\end{thebibliography}
```

Cả hai trả fake và keep; fake chỉ nằm trong thân macro chưa gọi. Lần sửa mới chưa giải quyết đúng context declaration nhiều dòng.

Hướng sửa: xác định span declaration bằng parsing balanced groups/token, có escaped braces/comment phù hợp; không lấy newline làm điểm kết thúc. Giữ nguyên entry thật sau declaration, loại entry trong declaration chưa gọi, vẫn mở rộng wrapper được gọi. Test riêng newcommand/renewcommand/providecommand/DeclareRobustCommand/def, một dòng/nhiều dòng, optional args và literal/code context.

### S18-05 — Bỏ cảnh báo hai bản thảo khác nhau vì đường dẫn docs (regression)

Vị trí: `src/m2/gather.py:429–431` trong `_is_auxiliary_candidate`.

Fixture gồm main.tex và docs/research.tex, cả hai documentclass article, title khác nhau, body khác nhau, đều có begin/end document. Đó là hai bản thảo độc lập trong input kiểm thử.

- Schema17: `multiple_root_candidates: research.tex, main.tex`.
- Schema18: candidates vẫn liệt kê cả hai, nhưng diagnostics rỗng.

Nguyên nhân: chỉ cần có component thư mục doc/docs/documentation là bị coi auxiliary, không xét nội dung bản thảo. Đây vi phạm điều kiện không loại manuscript thật chỉ bằng tên/path.

Hướng sửa: dùng nội dung/chứng cứ helper và quan hệ include; path chỉ là tín hiệu phụ. Giữ ambiguity khi có hai compilation khác nhau. Đối chứng với các helper/template thật của 8 trường hợp cũ để không khôi phục false ambiguity.

## S18-06 — Benchmark báo cáo không so sánh Schema17 với Schema18

Đây là lỗi **quy trình kiểm chứng**, tách riêng với năm nhóm runtime ở trên.

Script `scratch/benchmark_alternating.py` trong thư mục báo cáo đặt PYTHONPATH=baseline repo nhưng gọi `python -m src.m2.run_m2` không đặt cwd=repo_path. Khi cwd là repo hiện tại, Python tìm module tại cwd trước PYTHONPATH, nên baseline vẫn import code hiện tại.

Đối chiếu trực tiếp stats của đủ 1.667 bài trong từng lượt:

| Nhãn lượt | Schema thực | Ready | Parse s | Total s |
|---|---:|---:|---:|---:|
| bench_base_1 | 18 | 1463 | 12.458 | 17.494 |
| bench_curr_1 | 18 | 1463 | 12.529 | 17.501 |
| bench_base_2 | 18 | 1463 | 12.790 | 17.798 |
| bench_curr_2 | 18 | 1463 | 12.939 | 17.810 |
| bench_base_3 | 18 | 1463 | 13.075 | 18.003 |
| bench_curr_3 | 18 | 1463 | 13.166 | 18.065 |

Cả sáu receipt có cùng revision, dirty=true và diff chứa thay đổi Schema18. Do đó kết luận “Schema17→18 total +0,07%” chưa có giá trị so sánh. Không kết luận bản mới chậm hơn hay nhanh hơn từ phép đo này.

Hướng sửa phép đo: đặt cwd đúng repo cho từng subprocess, kiểm tra đường dẫn module/schema/source hash trước chạy, assert toàn bộ baseline stats là17 và current là18. Đọc receipt tại output/benchmark/benchmark_receipt.json (script cũ còn đọc sai đường dẫn), không thay bằng thời gian subprocess mà không ghi rõ. Chạy ít nhất 3 cặp fresh, đổi thứ tự theo cặp, cùng môi trường và cấu hình; so sánh parse/export/total/RSS, đồng thời xác minh đầu ra. Benchmark selector lớn 48MB/54keys/14entries phải được giữ như yêu cầu ban đầu, không thay bằng library nhỏ. Không cần dùng kết quả tốc độ để biện minh cho mất metadata.

## Điều kiện nghiệm thu còn thiếu

1. Sửa năm nhóm đã tái hiện và thêm regression test với **expected semantics**, chạy trên Schema18 để xác nhận test bắt được lỗi trước khi sửa.
2. Chạy lại suite, fixture dữ liệu cũ, fresh 268/396 và full 1667/2226; đối chiếu toàn artifact và giải thích mọi khác biệt trên bài ready cũ. Không chỉ dùng số ready để suy ra đúng metadata.
3. Chạy benchmark baseline thật sau khi source đã ổn định. Hiện chưa có bằng chứng hợp lệ để xác nhận yêu cầu thời gian không tăng.
4. Test migration mới hiện tạo cache bằng Schema18 rồi đổi số schema thành17. Nó kiểm được cơ chế invalidation theo version, chưa thay thế kiểm tra cache **thực sự tạo bởi Schema17**. Bổ sung bước dùng output17 thật, rebuild18, skip lần kế tiếp và corruption rebuild. Đây là khoảng trống kiểm chứng, không khẳng định cache đang lỗi.

## Evidence có thể đọc và chạy lại

Thư mục: `data/m2_schema18_independent_review_20261115/`.

- `schema17_probes.json`, `schema18_probes.json`: kết quả nguyên bản của sáu fixture thuộc năm nhóm.
- `probe_body.py`: input và mã tái hiện. Chạy từ repo tương ứng với `PYTHONPATH=<repo> python /absolute/path/probe_body.py`; cần cwd đúng repo như phần benchmark.
- `corpus_diff.json`, `old_ready_changes.diff`, `targeted_check.json`: đối chiếu thật17/18 và các mục tiêu inventory.
- `parquet_graph_check.json`: multiset JSONL/Parquet và graph endpoints.
- `benchmark_evidence.json`, `reported_benchmark_script.py`: chứng cứ baseline sai.
- `tests-with-corpus.log`, `fresh17.log`, `fresh18.log`: kết quả chạy độc lập.
- `reviewed_source_hashes.json`: hash các file source/test được review; kết luận áp dụng cho đúng trạng thái này.
- `audit_outputs.py`, `check_parquet.py`: script đối chiếu; đường dẫn temporary output ghi rõ trong script.
