# Kiểm tra Schema20 và giải thích203 bài còn bị loại

## Kết luận

**Không có căn cứ nói toàn bộ203 bài là lỗi M1 hoặc hoàn toàn ngoài trách nhiệm M2.** Chẩn đoán hiện tại tách input/phụ thuộc chưa đủ với root/backend chưa có quyết định đáng tin. Đó không phải kết luận các bài vĩnh viễn không xử lý được. Khi có definition, root policy hoặc backend evidence đúng, xử lý tiếp và nghiệm thu; không viết bản vá đoán để nâng ready.

Bản sửa20 giải quyết đúng các case gốc B1/B2/B3/B4, thêm2606-16662 vào ready. Tuy nhiên phần IfFileExists mới còn hai trường hợp chưa đạt có fixture/oracle: thay đổi literal trong verbatim (regression so19), và bỏ sót nested conditional (phần B4 chưa hoàn tất).

Không sửa source sản phẩm trong lần review này. Đúng nhánh `Danh-test-M2`, schema20 trong working tree, HEAD bdf6664 là base18.

## 1.203 bài: trách nhiệm và cách xử lý đúng

| Nhóm | Bài | Versions thực tế | Cần làm gì |
|---|---:|---:|---|
| Không tìm được bibliography definition trong prepared version |159|235|Đối chiếu source/library đúng version và archive gốc; khôi phục definition bị thiếu ở nơi nó thất lạc. M2 không được bịa entry hoặc xóa citation.|
| Root review |22|35|Xác định compilation/tài liệu chính và scope supplement theo metadata/căn cứ tác giả/contract; chưa đủ căn cứ thì không ép chọn.|
| Upstream blocked |10|23(12blocked)|Xử lý download/staging upstream, giữ mọi version. Không tắt kiểm unsafe/case collision hoặc xóa version.|
| Dependency review |6|11|Lấy dependency đúng hoặc chứng minh rõ M2 đọc sai context/không cần dependency cho semantics; không blanket-ignore.|
| Backend/case review |5|8|Xác nhận backend từ class/style thực sự dùng hoặc oracle phù hợp; sau đó áp exact/unique alias đúng policy.|
| Thiếu body2606-15889 |1|1|Khôi phục paper/main_final_body_arxiv.inc; giữ failed khi chưa có body.|
| **Tổng** |**203**|**313**|Không đồng nghĩa203 lỗi code hoặc203 lỗi M1.|

176 bài nằm trong nhóm triệu chứng input/phụ thuộc;27 bài là root/backend review. Ngay trong nhóm input/phụ thuộc vẫn phải kiểm parser có đọc sót hoặc đi nhầm nhánh không:2606-16662 vừa được chuyển khỏi dependency review sau khi có bằng chứng là ví dụ cụ thể. Không dùng tên nhóm để miễn kiểm tra M2.

###159 bài thiếu definition

Hồ sơ hiện có ghi citation source file/dòng, key và thư viện đã tìm trong prepared version. Phạm vi kết luận là **prepared version**, không phải khẳng định tác giả hoặc M1 chắc chắn làm sai. Nếu archive gốc có definition nhưng preparation làm mất thì xử lý upstream; nếu prepared có definition hợp lệ mà parser bỏ sót thì sửa M2 sau repro. Không dùng version khác hoặc library ngoài scope để che thiếu key.

###22 root review

Dữ liệu TeX tồn tại nhưng có nhiều compilation khác nhau. Ví dụ2606-16120 có manuscript main và một manuscript “A link Floer version of my ideas”;2606-16349 có ba draft;2606-16279 có supplementary table thật. Một heuristic chọn file tên main/lớn nhất không chứng minh đó là compilation đúng hoặc supplement được phép bỏ. Cần quyết định scope/root có chứng cứ; M2 phải triển khai quyết định đó đúng, giữ ambiguity khi chưa có.

###5 backend review

2606-16398,16734,17016,17050,17146 có key khác case trong library. **Không mặc định cả5 dùng Biber.** Chưa đủ evidence về backend của document thật; oracle BibTeX resolve được một key chỉ chứng minh semantics BibTeX, không chứng minh document thật dùng backend ấy. Có evidence BibTeX và target duy nhất thì resolve; Biber thì exact; thiếu evidence thì review. Không global casefold hoặc whitelist tên class để giảm số.

###6 dependency và10 blocked

6 bài:15791(colordefs),15794(epsf),16087(amssym),16437(xy),16842(epsf),17163(amssym.tex). Missing input trong prepared là có thật; chưa chứng minh toàn bộ macro/dependency đó được phép bỏ. Một dependency có trên máy TeX local không chứng minh Colab/prepared có nó.

12 blocked versions của10 bài có evidence7HTTP404,3case-colliding archive paths,2unsafe archive paths. Đó là lỗi/trạng thái download hoặc staging trước parser, không được chữa bằng M2 bỏ version hay tắt chặn.

###Ý nghĩa của “giữ nguyên10.276 unresolved diagnostics”

Đã đối chiếu **tập key theo từng version**, không chỉ tổng:20 giữ nguyên các trường unresolved của19 trên corpus đang kiểm. Điều này chứng minh không lén làm mất cảnh báo, **không chứng minh mọi chẩn đoán đã là kết luận nguyên nhân cuối cùng**. Khi khôi phục input hoặc chứng minh/fix được parser/backend, số unresolved phải giảm đúng; không đặt mục tiêu cố định giữ10.276.

## 2. Những phần20 đã kiểm chứng tốt

- Full suite độc lập: **802passed,4skipped,163subtests**,15.72s.4skip do thiếu snapshot6/7/10/15. Không phải800 như báo cáo.
- Re-run fixture Biber parent: child không nhận metadata từ wrong-case Parent; fixture verbatim declaration cũ giữ first+keep và year2020/2021. Năm fixture gốc18 vẫn đúng.
- 2606-16662 chỉ đổi gate false→true; cả hai versions parsed,3JSONL giữ nguyên so19.
- Chạy **fresh độc lập** source20 trên1667papers/2226versions,1464ready,10276unresolved;5001artifact khớp byte output20 đã bàn giao,0mismatch,process hoàn tất returncode0. Các lỗi conditional fixture dưới đây không được gán thành lỗi bài thật chỉ từ kết quả này.
- Đối chiếu output20 đã bàn giao với output19 được review:11artifact thay đổi trên6bài, chỉ1paper đổi ready là16662. Các JSONL16662 không thuộc11artifact nội dung thay đổi.
- Parquet kiểm độc lập multiset:672751elements/837215hierarchy/59418bibtex, thiếu/thừa0, không lẫn excluded. Graph/ID/hash/count checks không phát hiện lỗi toàn vẹn trong output đã bàn giao.
- Selector48MB đo5cặp độc lập18/20 đổi thứ tự:median0.563298/0.563506s, cùng54rows/hash. Trace hai library mỗi library một pass. Hồi quy gần gấp đôi của19 đã được loại; không gọi chênh lệch0.000209s là bằng chứng code chậm hoặc nhanh hơn.
- Benchmark provenance JSON của20 khớp source hash hiện tại. Median full corpus đã bàn giao18/19/20 total18.109/18.500/18.121s; source/module/schema được kiểm riêng. Chênh lệch+0,07% không tự chứng minh “tương đương tuyệt đối”.

## 3. S20-01: IfFileExists trong verbatim bị thực thi (regression)

Fixture hợp lệ:

```tex
\documentclass{article}
\begin{document}
\begin{verbatim}
\IfFileExists{m2_proven_absent_literal.tex}{KEEP_TRUE}{KEEP_FALSE}
\end{verbatim}
Real text.
\end{document}
```

pdflatex compile returncode0. Trong verbatim, toàn bộ dòng là literal.19 giữ chuỗi IfFileExists cùng cả hai nhánh trong flattened text và exported element.20 đổi literal thành chỉ`KEEP_FALSE`. Cả hai vẫn ready; gate không phát hiện nội dung bị sửa.

Nguyên nhân: `_Flattener._resolve_conditional_includes()` tại `src/m2/gather.py:330` tìm regex trên toàn text trước khi loại vùng literal/uncalled context. Đây là cùng lớp lỗi context mà declaration finder vừa phải bảo vệ, nay xuất hiện ở reducer khác.

Hướng sửa: xác định/giữ literal context trước conditional evaluation, không rewrite token trong verbatim/code hoặc macro chưa gọi. Giữ nguyên literal byte/content theo semantics normalizer đã hỗ trợ; test pipeline, không chỉ test số rows/ready. Chưa có paper ID corpus được chứng minh mắc fixture này.

## 4. S20-02: Nested conditional còn false missing include

Fixture:

```tex
\documentclass{article}
\IfFileExists{m2_proven_absent_outer.tex}{}{\IfFileExists{m2_proven_absent_inner.tex}{\input{m2_proven_absent_inner}}{\typeout{NESTED_FALLBACK}}}
\begin{document}Real scientific text.\end{document}
```

Hai file không tồn tại. LaTeX compile returncode0, log xác nhận NESTED_FALLBACK.20 vẫn báo missing inner,partial,notready.19 cũng partial: **đây là phần B4 chưa sửa hết, không gọi là regression mới20**.

Nguyên nhân: sau khi thay outer conditional bằng nhánh được chọn, reducer đặt pos ở cuối replacement, bỏ qua conditional con mới nằm trong replacement. Pass input phía sau vẫn nhìn thấy input thuộc true branch của inner.

Hướng sửa: xử lý nhánh được chọn theo context đến khi các conditional có thể xác định đã được xử lý, có giới hạn depth/work; không đọc inactive branch. Bảo vệ nested true/false, fallback có nội dung, file tồn tại, literal và filename động. Không đổi unknown/system-package checks thành false hàng loạt. Chưa có paper corpus được gán lỗi này.

## 5. Các sai lệch trong báo cáo cần chỉnh

- Bảng versions của203 nhóm đang ghi247/34/12/9/10/1 không khớp inventory; số đúng235/35/23/11/8/1,total313.12 của blocked là số phiên bản bị chặn, không phải toàn versions của10bài.
- `scripts/compare_all_artifacts.py` trỏ BASE_DIR đến `true_bench_base_1` có schema17. `output/artifact_diff_summary.json` vì vậy là17vs20(72diff/65gate changes), không phải19vs20 như phần mô tả báo cáo. Review này đã tự so đúng19vs20, ra11diff/1gate change.
- Một số SHA256 ghi trong Markdown không khớp actual source; provenance JSON benchmark thì khớp. Cần lấy hash tự động để báo cáo, không suy từ việc đó rằng source đã bị đổi sau benchmark.
- Baseline18/19 Parquet thật là671290/835177/59404.20 là672751/837215/59418: thêm16662 rồi có4syntax elements/hierarchy ở các bài ready khác được bỏ/đổi trong reducer. Không sửa con số baseline xuống671286/835173 để trình bày chỉ còn một phép cộng.
- 11artifact diff gồm15856,15887,15945,15991,17049,17389. Không tự coi mọi diff là hồi quy:17049 dùng exact record metadata, một số control fragments được bỏ. Nhưng20 đã áp reducer cả PDF/flag/bbl/bib/bst, rộng hơn case glyph được chứng minh; cần giải thích scope/context từng thay đổi trước khi tuyên bố bảo vệ100% semantics.

## Evidence

`data/m2_schema20_independent_review_20261115/`:

- `pytest.log`: full suite thực tế.
- `original_regressions_recheck.json`, `schema18_fixtures_recheck.json`: các case gốc đã sửa.
- `probe_conditional_context.py`, `conditional_schema19.json`, `conditional_schema20.json`: input/flattened/pipeline before-after hai vấn đề còn lại.
- `run_conditional_oracles.py`, `conditional_tex_oracles.json`: LaTeX command,returncode,stdout. Không dùng pdftotext vì utility không có trong môi trường; kết luận literal dựa trên source context và exported text before/after, không tuyên bố đã trích PDF text.
- `corpus_diff.json`, `corpus_changes.diff`, `diagnostics_comparison.json`, `remaining_groups.json`: đúng baseline19,203IDs và tập key theo version.
- `integrity_parquet.json`, `corpus_integrity.log`: multiset và graph checks.
- `benchmark_selector.py`, `selector_independent.json`, `selector.log`:5cặp selector và scan profiles.
- `source_hashes.json`: source20 được review.
- `fresh_full.log`, `fresh_reproduction.json`: lượt chạy fresh độc lập đã hoàn tất,0artifact mismatch.

Việc tiếp theo cần phân biệt: sửa hai lỗi conditional có chứng cứ; còn203 bài thì giải quyết theo dữ liệu/root/backend từng trường hợp. Không đặt “giữ nguyên203” làm tiêu chí, cũng không ép chúng ready khi input/expected semantics chưa được xác định.
