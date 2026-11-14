# Kiểm kê tổng hợp lỗi còn lại — M2 schema 10, 12/11/2026

## Kết luận trong phạm vi kiểm tra

Đã xác minh **6 nhóm lỗi**: hai nhóm có ảnh hưởng trên paper thật trong corpus, bốn nhóm tái hiện bằng fixture cụ thể nhưng chưa tìm được paper bị ảnh hưởng trong corpus này. Không gọi các fixture thành lỗi của một article không có bằng chứng. Không có bảo đảm toán học rằng đây là mọi lỗi semantic của parser LaTeX.

Không sửa parser, dữ liệu M1/preparation hoặc gate trong lượt kiểm kê.

| ID | Nhóm | Bằng chứng corpus | Bằng chứng fixture |
| --- | --- | --- | --- |
| M2-01 | Context code literal chưa được giữ xuyên pipeline | 2606.15991 / 2606.16187 / 2606.16709 mất phần sau %, 2606.16412 mất ~, 2606.16893 có inline verb delimiter 6 và sentence merge | 7 phép giữ literal thất bại; literal citation làm paper partial; digit delimiter bị mở rộng macro |
| M2-02 | Không resolve inheritance của bibliography | 2606.16653: 22 distinct references, 44 key-version, journal=null dù entry cha có dữ liệu; Biber đối chứng trả journal đúng | Không cần dựa riêng fixture |
| M2-03 | Definition alias làm đổi key của citation bình thường | Chưa thấy collision cụ thể trong corpus | Full process: cite paperB nhưng lấy bibliography paperA và báo thiếu paperB |
| M2-04 | Key-list macro không được mở rộng nhất quán giữa citation commands | SMref với cite đã sửa; chưa thấy paper thất bại ở tám dạng còn lại | 8/14 command thuộc chính _CITE_COMMAND_NAMES trả key macro chưa mở rộng |
| M2-05 | Selector BibTeX vẫn cắt ở @ bên trong field | Chưa thấy bài mất entry vì pattern multiline này trong corpus | Full parse đọc keep; select_entries làm mất keep ở field chứa dòng @article |
| M2-06 | Lookahead math closer chưa giữ semantics providecommand | Crash cũ đã sửa; chưa thấy corpus có pattern gây lỗi này | Paired be/ee có providecommand bị bỏ qua theo LaTeX nhưng M2 báo unmatched và không tạo formula |

## Đã kiểm tra gì

- Xác nhận toàn bộ source hashes hiện tại giống source đã dùng cho fresh run schema 10 ở lượt review ngay trước. Không dùng output của code khác để kết luận cho code hiện tại.
- Dùng fresh output 1.667 publication / 2.226 version đã audit: 5.001 hashes/count/bytes đúng, hierarchy checks qua, Parquet khớp ready JSONL. Không cần lặp lại full parse khi source không đổi.
- Chạy lại toàn bộ tests/test_m2*.py: **639 tests passed, 109 subtests passed**, không skip. Đây là toàn bộ nhóm test theo tên file này, không phải chứng nhận mọi hành vi LaTeX.
- Rà lại toàn bộ **10.378 unresolved key-version** hiện tại: không tìm được literal key unresolved có entry parseable tương ứng trong các .bib/.bbl/.tex/.ltx đã scan. Không suy từ đó rằng tất cả là thiếu dữ liệu, vì macro/command có thể bị hiểu sai.
- Rà diagnostics toàn corpus, gồm root ambiguity/missing includes; không gán warning thành lỗi root/body khi chưa có bằng chứng.
- Quét code ở 210 candidate versions, sau gather/body filtering nhận diện **1.778 code spans**. Có 150 spans cần xem kỹ theo flags %, ~, $, commands. Các flags/candidates không đồng nghĩa số lỗi đã xác nhận.
- Không thấy literal citation trong active code tạo thêm unresolved trên corpus hiện tại; có lỗi này ở fixture đã chạy.
- Quét 25 .bib có crossref, đối chiếu cited children và parent thực có trong file active; dùng Biber 2.20 làm oracle độc lập cho case 2606.16653.
- Chạy thêm matrix probes và full-process fixtures dưới đây, không sửa source người dùng.

## M2-01 — Code literal mất context

### Bằng chứng nguồn thật

| Paper/version | File/dòng | Đúng trong source | Sai trong output |
| --- | --- | --- | --- |
| 2606.15991 v1 | sections/design.tex:404 | bh1 % H | bh1 |
| 2606.16187 v1 | chapters/21-semantics.tex:55 | arr[x % 16]; | arr[x |
| 2606.16709 v1 | paper_content.tex:476 | c%value = help_add_fp16_fp16(a%value, b%value) | c |
| 2606.16412 v1/v2 | note2.tex:964 / :973 | sum(i = 1, #f~, f[i,2] * (f[i,1] - 1)) | sum(i = 1, #f , f[i,2] * (f[i,1] - 1)) |

Ba case % được trace: gather và macro expansion giữ đúng; hierarchy.strip_comments cắt nội dung. Code ~ còn nguyên tới cleanup nhưng _TILDE_RE biến ~ thành khoảng trắng. Đây đều là literal code trong lstlisting/minted/verbatim, không phải formatting prose hay TeX comment.

2606.16893 v2, arxiv-informath-2026.tex:981 dùng verb với delimiter 6 để in literal dollar. find_code_span_end trả None cho verb6$6; fixture cùng delimiter còn khiến eq wrapper trong code bị mở rộng. Ở source thật, đoạn bắt đầu Thus, symbolic renderings bị gom thành một sentence dài 1.376 ký tự. Biến thể chỉ thay literal dollar bằng cách viết escaped-dollar tương đương về ký tự hiển thị tạo sentence tại đó dài 122 ký tự, tổng tree tăng 734 → 745 sentence. Đây là bằng chứng ranh giới sentence bị ảnh hưởng bởi diễn giải sai inline code/literal dollar; không dùng chênh count làm accuracy chung.

### Bằng chứng fixture đã chạy

Các literal bên trong verbatim đều không được giữ đầy đủ tới tree normalized:

1. value = x % 16; → mất phần % trở đi.
2. sum(i = 1, #f~, f[i,2]) → mất ~.
3. textbf{literal} có backslash → bị unwrap thành literal.
4. label{literal-label} có backslash → bị xóa.
5. renewcommand{foo}{bar} có backslashes → bị xử lý như declaration hoạt động.
6. begin{equation}x=y end{equation} có backslashes → mất literal environment delimiters.
7. cite{literal-key} có backslash, khi rename_map đổi key → literal code cũng bị đổi.

Full-process fixture chỉ có một cite{literal-example} nằm trong verbatim, không có citation hoạt động thật: M2 ghi unresolved literal-example và export_ready=False. Không có paper thật nào được gán lỗi này khi scan không thấy.

### Nguyên nhân và hướng sửa

Không chỉ là lỗi riêng ký tự %. Context code được nhận diện ở một số bước nhưng bị mất khi hierarchy bỏ delimiters/chuyển thành sentence; các bước normalize_math/clean/rename_cites/cite_keys sau đó xử lý literal như TeX hoạt động. _protected_spans của sentence splitting cũng chưa xử lý mọi inline code form.

Cần một luồng bảo toàn context code đến output; chỉ thực hiện comment removal, formatting/math/citation transformations trên phần hoạt động thật. Bảo vệ cả code trong figure/table và code block thông thường; không vá riêng từng ký tự hoặc từng command. Giữ semantics escapeinside/mathescape/caption của listing ở phạm vi đã xác minh, không coi mọi annotation trong listing là literal khi cấu hình cho phép TeX.

Các lỗi literal %/~ này đã có trước schema 10; không gán là regression mới của lần sửa scope vừa rồi. Hai mẫu trước đó minted eq và verbatim bstctlcite đã sửa đúng, nhưng không phủ hết code processing.

## M2-02 — Bibliography inheritance chưa được resolve

Paper **2606.16653 v1/v2**, source biblatex.bib. Ví dụ v2:

```bibtex
@xdata{_computmethapplmecheng,
  publisher = {Elsevier},
  issn = {0045-7825},
  journaltitle = {Computer Methods in Applied Mechanics and Engineering},
  shortjournal = {Comput. Meth. Appl. Mech. Eng.},
}

@article{Gangl_2020ac,
  author = {Gangl, Peter},
  crossref = {_computmethapplmecheng},
  date = {2020},
  ...
}
```

Entry cha ở v2 dòng 896; child ở dòng 35343. M2 output journal=null cho Gangl_2020ac và Gangl_2022aa, dù source có tên tạp chí trong parent. Egger_2022ab tương tự với parent Journal of Mathematics in Industry.

Đã chạy độc lập:

```text
biber --tool --output-resolve-crossrefs --output-resolve-xdata ...biblatex.bib
```

Biber 2.20 resolve đúng journaltitle cho các child nêu trên. Không tự suy rằng crossref trỏ tới xdata hợp lệ: đã dùng backend thật để kiểm. Oracle output đối chiếu cho **22 distinct keys / 44 key-version** có journal null sai. Parent journal trong v1/v2 khớp giá trị đã đối chứng.

Paper hiện partial do Krenn_2025ab thiếu, nên các entry này chưa đi handoff; đây vẫn là mất metadata trong working output, không phải thiếu dữ liệu nguồn. Không yêu cầu sửa key Krenn_2025ab trong phạm vi này.

Nguyên nhân: selector/extract chỉ giữ cited entries rồi _bib_record_to_entry đọc fields của child, không resolve dependency closure hoặc inheritance.

Hướng sửa: nạp parent/xdata dependencies cần thiết để resolve các fields được hỗ trợ, child fields ưu tiên, chống cycle/missing parent, không xuất parent như một scientific citation chỉ vì dùng để kế thừa. Giữ lọc sớm bibliography và benchmark anthology 48 MB. Biber dùng để đối chứng trong audit, không mặc định thêm Biber làm runtime dependency của M2.

## M2-03 — Alias display label làm đổi citation key thật

Fixture:

```tex
\defcitealias{paperA}{paperB}
\cite{paperB}
```

Theo command signature, paperB trong cite là key thật; display label của paperA không đổi ý nghĩa cite{paperB}. Nhưng cite_keys hiện trả paperA vì defcitealias_map ánh xạ display label → key trên toàn text.

Đã chạy process_paper với refs.bib chứa hai tài liệu riêng biệt:

- Có alias definition: output bibliography chỉ paperA, unresolved paperB, partial/not ready.
- Bỏ alias definition không được sử dụng: output bibliography paperB, không unresolved, parsed/ready.

Không thiếu dữ liệu. Chưa thấy collision này trong corpus hiện tại; đây là fixture hợp lệ được tái hiện end-to-end.

Hướng sửa: không rewrite key của cite bình thường bằng display-label map. citetalias/citepalias nhận key thật của reference; alias label chỉ là metadata hiển thị. Giữ đúng source order/scope nếu lưu alias definitions.

## M2-04 — Key-list macro mở rộng không nhất quán theo citation command

Test cùng definition Refs chứa alpha,beta qua **14 tên command trong chính _CITE_COMMAND_NAMES**.

Sáu dạng hoạt động; tám dạng không mở rộng và vẫn để key macro:

- citealp
- autocite
- footcite
- supercite
- citeauthor
- citeyear
- Citet
- Citep

SMref với cite trên 2606.17323 đã được sửa; không nói case đó còn hỏng. Không tìm được paper thật của corpus đang bị tám pattern này; findings là fixtures đã chạy.

Nguyên nhân: _CITE_CALL_MACRO_RE, regex đăng ký key_list và _CITE_COMMAND_NAMES dùng các tập command khác nhau. Một số text thoát fast path quá sớm; một số không đăng ký macro dù bộ xử lý lời gọi nhận command.

Hướng sửa: dùng chung command signatures cho discovery/precheck/registration/expansion, giữ fast path và phân biệt configuration commands. Test tất cả signatures đã tuyên bố hỗ trợ, star/options/case, scope/redefinition và macro chưa resolve được.

## M2-05 — Bib selector cắt nhầm entry bên trong field

Fixture cân bằng, full parse của M2 đọc được cả keep và drop:

```bibtex
@article{keep,
 title = {A demonstration:
@article{fake, title={not a separate entry}}
end of title},
 year = {2024}
}
@article{drop, title={D}, year={2025}}
```

select_entries(text, {keep}) coi dòng @article{fake...} trong title là một entry mới. Chunk keep bị cắt, parse_bib_text của selected chunk trả **[]**, trong khi full parse có keep đầy đủ.

Chưa thấy pattern này làm mất một entry trong corpus hiện tại. Không gán nó cho các paper @ trong field đã sửa trước.

Nguyên nhân: heuristic prefix dòng trong bib.py::select_entries không theo dõi lexical state của field/entry.

Hướng sửa: xác định entry spans ở top level theo brace/quote/comment state; skip nhanh entry không cần chọn mà không parse/materialize toàn bộ fields. Không quay về parse toàn thư viện 48 MB hoặc chấp nhận hotspot chậm 17 lần. Giữ string/preamble/concatenation/parentheses/nocite và malformed-entry recovery đã hỗ trợ.

## M2-06 — Math-closer lookahead vẫn ghi đè providecommand sai

Input đã chạy:

```tex
\newcommand{\be}{\begin{equation}}
\newcommand{\ee}{\end{equation}}
\begin{document}
\be x=y \providecommand{\ee}{IGNORED}\ee
\end{document}
```

ee đã tồn tại, providecommand không được thay nó. Expected một formula. M2 trả nguyên aliases, diagnostics unmatched_math_opener be và unmatched_math_closer ee; tree có **0 formula**.

Crash KeyError ở vòng expansion chính đã sửa. Đây là nhánh khác: _find_matching_closer mô phỏng definitions nhưng không áp dụng cùng semantics providecommand, nên làm mất closer trong scope mô phỏng. Chưa thấy pattern này xuất hiện ở corpus hiện tại.

Hướng sửa: chia sẻ quy tắc cập nhật definition/scope giữa main expansion và lookahead, không chỉ sửa dictionary access ở main loop. Test paired opener/closer, wrapper, providecommand existing/nonexisting, redefinition và nhiều nhóm lồng nhau.

## Không đưa vào danh sách lỗi cần sửa

- Missing .inc, dữ liệu/reference/dependency đầu vào thiếu: theo phạm vi người dùng, không sửa M1/preparation hoặc tạo dữ liệu thay thế.
- 91 empty_no_tex và 12 blocked_input không tự coi là lỗi M2.
- 42 root ambiguity diagnostics không phải bằng chứng chọn sai root; chưa có case sai root mới được chứng minh.
- Không gọi toàn bộ 10.378 unresolved còn lại là lỗi parser hoặc lỗi input.
- Không coi chênh count, warning hoặc null field bất kỳ là lỗi nếu chưa truy được giá trị đúng trong source/oracle.

## Các sửa đã xác nhận vẫn được giữ

- Năm nhóm semantic của schema 9 đã qua tests nguồn thật; 33 false unresolved không quay lại.
- KeyError providecommand scope con đã hết trên probe cũ.
- Minted wrapper call và literal bstctlcite trong verbatim của probe cũ đã được giữ.
- Cache migration/hash/corruption, hierarchy/Parquet checks đã qua trong source snapshot hiện tại.
- Hiệu năng hiện tại dùng benchmark paired đã lưu của đúng source hashes, không chạy lại chỉ để lấy số đẹp: median parse+export schema 9 → 10 tăng 2,19%, RAM gần như giữ nguyên. Không tuyên bố runtime không tăng.

## Thứ tự sửa chung để tránh vá rời rạc

1. Giải quyết context code xuyên pipeline, gồm các manifestations ở M2-01 cùng lúc.
2. Resolve bibliography dependencies/metadata bằng tập entry cần thiết, không nạp cả thư viện.
3. Sửa citation signatures và bỏ display-label rewriting sai.
4. Sửa selector lexical spans và semantics lookahead.
5. Mỗi finding có regression fixture fail-before/pass-after; các case corpus phải có assertion nội dung thực.
6. Sau toàn bộ thay đổi: tests M2, fresh 1.667 paper, kiểm toàn bộ JSONL diff/status/gate/tree/hash/Parquet, cache migration và paired benchmark với baseline tối ưu hiện tại. Mọi output thay đổi phải có nguyên nhân; lỗi mới/tái phát phải được sửa hoặc rollback phần gây lỗi trước khi chấp nhận.

## Bằng chứng máy đọc

Thư mục: data/m2_comparison_20261111/inventory_schema10/

- probe_matrix.json: literal code, alias unit, citation command matrix, selector và full-process false gate.
- extra_proofs.json: alias full-process A/B, numeric inline delimiter, source thật sentence boundary và tilde.
- confirmed_inheritance_loss.json: child/parent/oracle/output của 44 key-version metadata sai.
- crossref_candidates.json: 48 cited-child/parent observations trước lọc kết luận.
- lookahead_scope_probe.json: expected formula và actual diagnostics/tree.
- unresolved_all.json / unresolved_candidates.json: rà 10.378 unresolved hiện tại.
- code_spans.json / code_citation_candidates.json / gather_code_candidates.json: scan candidates, không phải tất cả đều lỗi.
- scan_counts.json: coverage code scan.

Bằng chứng % và full corpus ở lượt review cùng source hashes:
- data/m2_comparison_20261111/remaining_schema8/schema10_review_probes.json
- data/m2_comparison_20261111/remaining_20261112/review_schema10_20261112.json
- data/m2_comparison_20261111/remaining_schema8/schema10_performance_verified.json

Nguồn semantics tham chiếu:
- Natbib citation aliasing: https://mirror.ctan.org/macros/latex/contrib/natbib/natbib.pdf
- Biblatex inheritance: https://mirrors.ctan.org/macros/latex/contrib/biblatex/doc/biblatex.pdf
- LaTeX literal text: https://tug.ctan.org/info/lshort/english/lshort.pdf

Đây là danh sách tổng hợp các lỗi đã có chứng cứ trong lượt audit này, không phải cam kết đã chứng minh parser đúng cho mọi LaTeX có thể tồn tại.
