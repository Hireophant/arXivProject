# Các lỗi và tồn đọng có bằng chứng sau rà toàn corpus — 12/11/2026

Phạm vi: ZIP `Milestone2-20261112T024153Z-1-001.zip`, schema 7, 1.667 publication / 2.226 version, so trực tiếp với preparation và code b8f9093. Đây là audit và hướng sửa, chưa sửa parser.

Không khẳng định đã tìm ra mọi lỗi semantic tiềm ẩn. Danh sách bên dưới tách rõ **lỗi được tái hiện** với **trạng thái cần dữ liệu/review**; không coi mọi diagnostic là bug.

## Bằng chứng đầy đủ

Thư mục `data/m2_comparison_20261111/remaining_20261112/`:

- `confirmed_proofs.json`: raw source, bước trung gian và output sai của sáu nhóm bên dưới.
- `papers.csv`: đủ 1.667 paper, gate và số unresolved.
- `versions.csv`: đủ 2.226 version, trạng thái, root, root candidates, dependency thiếu và key unresolved.
- `unresolved_citations.csv`: đủ 10.424 cặp key-paper-version, file bibliography hiện có và quan sát key trong file đang active.
- `diagnostics.csv`: mọi diagnostic hiện được lưu.
- `upstream_blocked.csv`: đủ 12 version bị chặn ở preparation và lỗi M1 ghi nhận.
- `summary.json`: tổng hợp; tránh cộng diagnostic trùng thành số version.

## 1. Cleanup làm hỏng dấu ngoặc math — 2606.16433, 2606.17179

Raw source của hai bài có công thức đóng đúng. Sau normalize_math vẫn có `\end{equation}` đúng; sau clean thì mất dấu `}` cuối và hỏng dấu ngoặc tập hợp trong thân bài.

Nguyên nhân đã trace: `_SWITCH_GROUP_RE` nhận cả `{` nằm trong `\{` là mở group, `_unwrap_switch_groups` tìm dấu đóng bằng logic group rồi gỡ nhầm tới cuối expression. Token `\{` là control symbol in dấu ngoặc, không phải group opener.

Probe:

```tex
\begin{equation}\left\{\rm x\right\}\end{equation}
```

`clean` hiện trả:

```tex
\begin{equation}\left\x\right\}\end{equation
```

Hai formula sai được chia sẻ qua v1/v2 của mỗi bài và vẫn export-ready.

Hướng sửa: nhận escape theo odd/even backslashes, chỉ unwrap group TeX thật; không sửa bằng append dấu `}` ở cuối. Giữ cleanup formatting và cấu trúc toán hợp lệ; thêm semantic gate tối thiểu bắt chính các lỗi wrapper/empty đã chứng minh sau normalize.

## 2. Formula rỗng vẫn thành semantic node — 2606.16251, 2606.16462

- 2606.16251 v1: source có đúng `$$$$` giữa hai bước chứng minh. Parser giữ thành formula `$$$$`; bài export-ready.
- 2606.16462 v2/v3: source có hai equation environment rỗng ở mỗi version, output còn hai element rỗng distinct theo occurrence sau dedup. Paper không export-ready vì vấn đề khác.

Đây là empty display sẵn trong source, không bịa ra missing math. Cần loại node không có semantic payload sau cleanup, lưu diagnostic/count nếu cần; không tạo công thức giả. Các công thức `0`, phương trình ngắn hoặc có label và body thật phải được giữ. Không sửa nguồn preparation.

## 3. Equation macros hợp lệ chưa được nhận — bốn paper

| Paper / version | Definition thật | Diagnostic hiện tại |
| --- | --- | ---: |
| 2606.15814 v1 | `\def\beq{\arraycolsep=1.5pt\begin{eqnarray}}`, `\def\eeq{\end{eqnarray}}` | 59 unmatched closer |
| 2606.15827 v1 | Cùng mẫu trên | 96 |
| 2606.16315 v1 | `\newcommand{\be}[1]{\begin{equation}\label{#1}}`, `\newcommand{\ee}{\end{equation}}` | 1 |
| 2606.17149 v1 | `\newcommand{\ben}{\begin{eqnarray}\displaystyle}`, `\newcommand{\een}{\end{eqnarray}}` | 1 |

**157 occurrence nhưng chỉ 4 version**, không phải 157 version.

Đã đọc output thấy `\beq...\eeq`, `\be{eq:nlkpm.}...\ee`, `\ben...\een` nằm trong sentence thay vì formula leaf. `_parse_env_pair` chỉ nhận replacement text chính xác là begin/end nên không hiểu prefix formatting, suffix displaystyle hoặc label argument.

Hướng sửa: hỗ trợ giới hạn đúng các syntax đã có bằng chứng; nhận arguments có balanced parsing, giữ scope/thứ tự/providecommand/redefinition/code protection đã sửa. Không bỏ diagnostic để tăng gate; chỉ giải diagnostic khi cặp thực sự được nhận và thành formula.

## 4. Selector BibTeX cắt nhầm @ trong field — ba paper

| Paper | Key bị mất | Version có entry local bị selector cắt |
| --- | --- | --- |
| 2606.16149 | nguyen_diagnostic_2026 | v1–v3 |
| 2606.16428 | ref11, ref25 | v1–v3 |
| 2606.16852 | castleGfStill | v1–v2 |

Tổng **11 cặp key-paper-version**, bốn key theo phạm vi paper.

Cả 11 trường hợp: `parse_bib_text` trên file đầy đủ đọc được entry; `select_entries(raw,{key})` cắt cụt và parser sau selector trả rỗng. Đây là lỗi code, không phải thiếu dữ liệu.

Nguyên nhân: `_ANY_ENTRY_RE.finditer` chạy trên toàn raw text rồi coi match kế tiếp là ranh giới entry, kể cả `@` trong quoted/braced field. Ví dụ booktitle `Learning @ Scale (L@S '24)` hoặc title bắt đầu `@devjoshstevens {{Still}}...`. Bằng chứng có full entry và selected source bị cắt trong JSON.

Hướng sửa: selector theo lexical state/top-level entry boundaries, balanced braces/quotes/comments/escapes. Giữ lọc theo citation và @string/@preamble/nocite; không bỏ filter rồi parse toàn thư viện anthology 48 MB cho mỗi paper. Có sẵn logic fast parser nhận đúng boundary để tái sử dụng. Benchmark file lớn và toàn corpus sau sửa.

Không hardcode tổng unresolved phải giảm đúng 11: union liên version có thể làm một entry khôi phục giải thêm citation ở version khác. So từng key/mapping với nguồn.

## 5. Harvmac chỉ được giữ text, chưa parse đúng — 2606.15794

Lỗi cắt tại endgroup đã hết. Tuy nhiên:

- v1 có 86 lần gọi `\eqn`, 5 `\newsec`, 19 `\lref`, 1 `\listrefs`.
- v2 có 92 `\eqn`, 5 `\newsec`, 26 `\lref`, 1 `\listrefs`.
- Output có 412 sentence, không có section; chỉ một formula là code definition chứa `#2`, `#1` của harvmac, không phải equation của body.
- BibTeX = 0 dù reference text có sẵn trong các `\lref`.
- Hai version vẫn partial, không vào handoff.

Hướng sửa: làm adapter Plain TeX/Harvmac dựa trên definition và compilation path có provenance, trong phạm vi source đã đọc. Không parse library declarations thành nội dung; nhận body headings/equations/reference definitions và mapping đúng namespace. Không áp một regex thay mọi macro thành citation. Giữ raw/diagnostics và partial nếu còn nội dung chưa hiểu. Đây là phần hỗ trợ format riêng, nên làm phase riêng sau các lỗi nhỏ để tránh ảnh hưởng parser LaTeX đang đúng.

## 6. Receipt không truy được commit khi cwd khác repository

Receipt Colab có revision=unknown, dirty=false. Đã tái hiện helper hiện tại:

- Cwd workspace: revision b8f9093dd29756c42535aa95d55de0b54be76850.
- Cwd temporary directory: revision unknown, dirty=false, dù module vẫn được import từ workspace đó.

Hướng sửa: git query trỏ rõ repository thực của code bằng -C/cwd đã xác minh. Không coi không đọc được git là clean; ghi error/unverified. Không tự điền commit vào receipt cũ. Sửa reporting này không được đổi nội dung ba bảng.

## 7. Tồn đọng đã đếm đủ nhưng không tự gọi là lỗi parser

### Citation unresolved

230 paper / 288 version, 10.424 key-paper-version; 124 paper có cite unresolved nhưng BibTeX output bằng 0.

Trong 288 version unresolved: **186 không có file .bib/.bbl local**, **102 có**. Đây chỉ là quan sát file: bibliography còn được viết inline, nên không gán toàn bộ 186 thành lỗi crawl. Danh sách từng key/file trong CSV.

Đối chiếu active BibTeX local tìm thấy 11 trường hợp selector cắt hợp lệ ở nhóm 4. Không tìm thấy trường hợp selector hiện tại đã trả một entry parseable có đúng unresolved key rồi engine vẫn bỏ nó trong phép kiểm này. Các trường hợp còn lại cần kiểm inline bibliography, source mismatch hoặc recovery đúng version; không tự tạo metadata.

Ví dụ 2606.15736 chỉ có hai omegaSD.R1.tex; không có .bib/.bbl trong preparation. 2606.17150 chỉ có ms.tex v1/v2, vẫn 1.224 unresolved key-version và 0 BibTeX. Phải đọc nguồn/dependency hoặc lấy archive đúng version để giải, không sửa status thành parsed giả.

### Root chưa phân xử

42 version có multiple_root_candidates. Ví dụ 2606.15845 có bài chính Pak.Perra.CEP26.tex và template doc/elsdoc-cas.tex; 2606.15740 có future.tex/main.tex. Đã chọn working root nhưng còn diagnostic. Không chứng minh mọi root đang chọn là sai.

Cần dùng provenance của version, title/metadata phù hợp version, include graph, class/template evidence hoặc source archive để giải. Khi chưa đủ, giữ partial. Không áp “tên main/lớn nhất” thành bằng chứng duy nhất.

### Dependency thiếu

13 version thuộc bảy paper:

- 2606.15791 v1–v3: colordefs.
- 2606.15794 v1/v2: epsf.
- 2606.16087 v1/v2: amssym.
- 2606.16437 v1/v2: xy.
- 2606.16662 v1/v2: glyphtounicode.
- 2606.16842 v1: epsf.
- 2606.17163 v1: amssym.tex.

Không tự gọi tất cả là missing body hoặc tất cả là harmless library. Phân loại bằng nội dung/provenance, khôi phục đúng dependency khi có archive/evidence. Không bỏ gate đại trà.

### Source thất bại/chặn upstream

12 version blocked_input: M1 ghi HTTP 404, unsafe archive path hoặc case-colliding paths. Đủ IDs/version/error trong upstream_blocked.csv. Đó là trạng thái snapshot, không phải xác nhận HTTP hiện tại. Không vô hiệu safety checks để lấy source.

Một failed version là 2606.15889 v1: main_final_arxiv.tex input paper/main_final_body_arxiv.inc không có trong preparation. Có các section .tex khác nhưng không được tự đoán compilation order để dựng thay .inc. Recovery phải dựa source/archive đúng version.

91 empty_no_tex là trạng thái hợp lệ phải giữ, không phải lỗi cần biến thành parsed.

## 8. Cách sửa để giữ độ đúng/hiệu năng

- Lưu baseline schema 7 và raw artifacts; sửa theo phase, không gộp thành rewrite toàn engine.
- Viết failing tests bằng source snippets trong confirmed_proofs trước mỗi sửa.
- Sau mỗi phase: suites liên quan, paper lỗi và sentinel đã đúng; semantic revision mới phải invalidate cache cũ đúng một lần, cache mới vẫn resume.
- Sau toàn bộ: fresh 1.667 bài; diff từng JSONL, root, trạng thái, citation mapping, gate; giải thích mọi khác biệt bằng nguồn.
- Kiểm hash, tree, Parquet; không tắt gate hay bớt hashing để giữ số benchmark.
- Đo fresh/export/RSS/resume cùng máy, input, dependencies, worker count và boundary. Đo selector trên anthology.bib ~48 MB. Suy giảm rõ phải được tối ưu/đo lại, không gọi cached run là fresh.
- Không đặt mục tiêu ép đủ 1.667 paper export-ready; missing input/ambiguity chưa giải phải được giữ trung thực.
