# Review độc lập bản sửa Schema19 — 15/11/2026

**Kết luận: năm fixture gốc đã được sửa, nhưng chưa đạt yêu cầu nghiệm thu. Tái hiện được hai hồi quy mới so với Schema18, cùng hồi quy hiệu năng trên selector48MB. Không gán hai lỗi fixture này cho bài thật chưa có bằng chứng.**

## Trạng thái kiểm tra

- Đúng nhánh `Danh-test-M2`, HEAD `bdf6664e0450d4d0c3e1674964349f47fc1a3707`; source19 chưa commit. Không sửa source sản phẩm trong lần review này.
- Đọc attachment và `BAO_CAO_SUA_M2_SCHEMA19_20261115.md` của lần sửa; kiểm diff và source thực tế.
- SHA256 source hiện tại khớp source Schema19 được ghi trong benchmark đã bàn giao. Baseline18 dùng `/private/tmp/m2_baseline_schema18_repo`, đúng cwd/module/schema, không import nhầm source hiện tại.
- Chạy lại đủ fixture trong `probe_body.py`: same-line bibitem giữ lại, multiline fake bị loại, child giữ metadata khi Parent được cite bằng alias PARENT, collision hai library giữ unresolved, RequirePackage Biber không alias, manuscript trong docs giữ ambiguity. Những trường hợp gốc này đã sửa đúng.
- Full suite độc lập: **790 passed,4 skipped,163 subtests passed**,14.98s. Bốn test skip do thiếu snapshot lịch sử6/7/10/15. Bốn test memory-sampler ban đầu lỗi sysctl vì sandbox; chạy lại có quyền đọc tiến trình đã pass. Không tính lỗi sandbox là lỗi code.
- Con số **888 passed** trong báo cáo không khớp kết quả chạy trên đúng source hiện tại; cần sửa lại báo cáo hoặc cung cấp log/chính xác tập test giải thích chênh lệch. Không cộng subtests tùy ý vào số pytest passed.

## S19-01 — Biber kế thừa từ parent sai hoa/thường (regression)

Vị trí: `src/m2/bib.py:735` và`:744`, trong `resolve_bib_inheritance()`; caller tại`:1745` không truyền điều kiện backend. Casefold fallback được áp dụng cho mọi backend.

Input `.bib`:

```bibtex
@article{Parent,title={Parent},journal={Parent Journal},year={2020}}
@inproceedings{child,title={Child},crossref={parent}}
```

Document dùng `\usepackage[backend=biber]{biblatex}`, addbibresource refs.bib, cite child. `parent` khác `Parent`.

| Kết quả process_paper | Schema18 | Schema19 |
|---|---|---|
| Child journal | null | **Parent Journal** |
| Child year | null | **2020** |
| Export-ready | true | true |

Oracle thực: pdflatex tạo `.bcf`, rồi Biber2.20 xử lý fixture tối giản. Biber báo `I didn't find a database entry for crossref 'parent' in entry 'child' - ignoring (section 0)`. Metadata Schema19 đã lấy từ một parent mà backend không chấp nhận.

Đây không phải suy luận từ regex: đã chạy cả API `bib.extract`, pipeline `process_paper`, đối chứng source18 và Biber. Đây là regression fixture, chưa có paper ID corpus được chứng minh mắc lỗi.

Hướng sửa hẹp: không để inheritance casefold vô điều kiện. Việc tách alias khỏi ID gốc trong extract đã bảo vệ quan hệ Parent→child của fixture gốc; không cần dùng fallback toàn cục để chữa riêng vấn đề alias. Nếu giữ fallback cho backend BibTeX, phải truyền policy/backend có chứng cứ và kiểm uniqueness đúng scope; Biber giữ exact. Thêm test Biber wrong-case parent, Biber exact parent, crossref/xdata, parent qua nhiều file và alias BibTeX gốc. Không quay lại đổi header parent trước inheritance.

## S19-02 — Declaration trong verbatim nuốt reference thật phía sau (regression)

Vị trí: `src/m2/bib.py:994–999`, `_find_macro_declaration_spans()` chỉ loại match trong comment, không loại match trong literal/code span. `iter_bibitems` có tính code_spans tại`:1066` nhưng không dùng chúng khi tìm declaration.

Fixture bibliography:

```tex
\begin{thebibliography}{9}
\bibitem{first}First real. 2020.
\begin{verbatim}
\newcommand{\unfinished}{
\end{verbatim}
\bibitem{keep}Second real. 2021.
\end{thebibliography}
```

Đặt vào document article, cite first và keep. Text bên trong verbatim là literal, không phải declaration đang được thực thi. **pdflatex -no-shell-escape -halt-on-error biên dịch thành công, returncode0.**

| Kết quả | Schema18 | Schema19 |
|---|---|---|
| Bibliography keys | first,keep | **first** |
| First year | 2020 | **2021** |
| Unresolved | 0 | **1** |
| Export-ready | true | **false** |

Nguyên nhân: parser thấy newcommand có brace chưa đóng trong literal, tạo declaration span kéo tới EOF, làm keep nằm trong vùng bị mask. Body của first kéo qua reference sau, nên year của first cũng sai. Đã tái hiện bằng `iter_bibitems` lẫn `process_paper`, trên cùng input giữa source18 và19.

Hướng sửa: loại match nằm trong literal/code spans **trước khi** đọc balanced declaration; đồng bộ context giữa bộ tìm declaration và consumer. Bảo vệ verbatim/lstlisting/minted/code và các context literal parser đã hỗ trợ. Thêm test declaration-looking text/unbalanced braces bên trong literal followed by real bibitem; giữ các test declaration thật cùng dòng/nhiều dòng và wrapper thật đã được sửa. Không dùng cách bỏ toàn bộ body sau literal.

## S19-03 — Selector48MB chậm gần gấp đôi (hiệu năng bài thật)

Bài thật **2606-15815**, anthology.bib48.000.806bytes và custom.bib41.182bytes. Trường hợp này hiện được nhận backendBibTeX=false; không có alias BibTeX cần thực hiện. Bản mới vẫn xây chỉ mục toàn bộ key/casefold rồi quét lại để select.

Vị trí: `src/m2/bib.py:1681–1688`, index toàn library được chạy vô điều kiện; select lại tại`:1713–1715`.

Đo độc lập5 cặp, đổi thứ tự18→19/19→18, cùng máy/interpreter/input, output mới từng lần và không chạy workload nặng khác. Xác nhận module/schema đúng từng subprocess:

| Chỉ số | Schema18 | Schema19 |
|---|---:|---:|
| Median process_paper selector | **0.568102s** | **1.100048s** |
| Bibliography rows | 54 | 54 |
| Bibliography SHA256 | giống | giống |
| Lượt quét anthology bằng _iter_entry_spans | 1 | **2** |
| Lượt quét custom | 1 | **2** |

Chậm **93,64%**, cùng output. Trace riêng ghi lengths theo chars18=`[47969972,41102]`,19=`[47969972,41102,47969972,41102]`; UTF8 byte size lớn hơn char count là bình thường. Trace không dùng để tính median thời gian bên trên.

Benchmark do lần sửa cung cấp cũng ghi0.609814→1.145545s (~+88%), nhưng báo cáo vẫn đánh giá selector đạt hiệu năng. Điều này không đáp ứng mục tiêu giữ tối ưu đã đặt.

Hướng sửa: giữ exact-selection fast path khi không có backend/policy cho phép case alias; không xây global casefold index trong trường hợp đó. Khi cần alias, vẫn phải bảo toàn exact priority và collision toàn scope; có thể tái dùng kết quả scan/index để tránh quét cùng library lại vô ích. Đo lại selector và full corpus sau sửa, không bỏ kiểm collision để lấy tốc độ.

## Kiểm tra corpus và giới hạn kết luận

- Đối chiếu output đầy đủ Schema19 đã bàn giao với ZIP18: **5001/5001 artifact JSONL khớp byte**, tất cả stats là schema19, hash/count/bytes hợp lệ.
- Kiểm lại graph: không duplicate ID/key/edge, dangling, multiple parents, cycle hoặc root count sai trong output này. Gate cho phép parsed/empty_no_tex theo thiết kế; không tự đánh empty_no_tex thành lỗi.
- Kiểm độc lập multiset Parquet với JSONL ready:671290elements,835177hierarchy,59404bibtex; thiếu/thừa0, không có excluded paper lọt vào.
- Đầu ra corpus vẫn1463ready,204excluded. Hai hồi quy mới ở trên được chứng minh bằng fixture hợp lệ, không phải bằng chứng rằng các bài trong corpus hiện đang sai vì hai lỗi này.
- Đã chạy **fresh độc lập** code19 vào `/private/tmp/m2-schema19-independent-final/full`:1667papers/2226versions,1463ready,10276unresolved; **5001/5001 artifact khớp byte ZIP18**,0mismatch. Process hoàn tất returncode0. Log và kết quả đối chiếu giữ trong `fresh_full.log` và `fresh_reproduction.json` của thư mục evidence.

## Đánh giá benchmark full corpus và báo cáo nghiệm thu

Script `/private/tmp/run_alternating_benchmark.py` lần này đặt cwd đúng, xác nhận module/schema/hash và dùng output mới. Không lặp lỗi import baseline18 thành source19 như script cũ.

Số đo đã bàn giao: median parse12.608→12.660s(+0,41%), total17.651→17.722s(+0,40%), peak1155.922→1162.875MB(+0,60%). Ba cặp có số tăng nhỏ; chưa có phân tích đủ để tuyên bố chúng nằm trong sai số hoặc hoàn toàn không tăng. Không kết luận riêng chênh lệch0,4% là regression chắc chắn do code. **Selector gần gấp đôi là phần đã có đo lặp và trace nguyên nhân rõ.**

Báo cáo cần bỏ các tuyên bố “bảo toàn tuyệt đối”, “không có bất kỳ hồi quy nào”, “đáp ứng trọn vẹn mọi cam kết”. Kết luận có chứng cứ là corpus hiện tại giữ output, fixture gốc đã sửa, còn hai regression fixture và một regression hiệu năng cần xử lý.

## Evidence và bước nghiệm thu tiếp

Thư mục `/Users/danhtruongnguyenthanh/Documents/arXivProject/data/m2_schema19_independent_review_20261115/`:

- `probe_new_boundaries.py`, `new_boundary_schema18.json`, `new_boundary_schema19.json`: input và API before/after.
- `probe_pipeline.py`, `pipeline_schema18.json`, `pipeline_schema19.json`: chứng minh qua pipeline đầy đủ.
- `run_oracles.py`, `tex_biber_oracles.json`: LaTeX/Biber commands, returncodes, stdout, `.bbl`, `.aux`, warnings.
- `original_probes_schema19.json`: fixture gốc đã đúng.
- `pytest_unsandboxed.log`:790passed/4skipped/163subtests; `pytest.log` ghi lỗi sandbox ban đầu.
- `benchmark_selector.py`, `selector_independent.json`, `selector.log`:5 cặp raw results và scan trace.
- `corpus_comparison.json`, `integrity_parquet.json`, `corpus_integrity.log`: đối chiếu đầu ra đã bàn giao.
- `reviewed_source_sha256.json`: source được review, không áp dụng kết luận vô điều kiện cho sửa mới sau đó.

Sau sửa ba mục có chứng cứ trên: thêm regression test expected semantics, chạy lại targeted+full suite, cache migration, full fresh corpus và Parquet/artifact diff; benchmark selector/full corpus trên source cuối cùng. Không sửa204 bài input/review bằng heuristic để che kết quả, không đánh dấu hoàn tất khi còn kiểm tra chưa đạt.
