# Bổ sung bibliography bằng source gốc đã xác minh

> Hướng dẫn lịch sử cho pipeline `src/parsing` và
> `src/notebooks/milestone2_legacy.ipynb`. Notebook chính thức hiện dùng
> `src/m2` và có quy trình recovery riêng, mô tả trong README.

M1 vẫn giữ whitelist `.tex/.bib` theo đề. M2 có thể đọc thêm một gói recovery riêng; không sửa raw, receipt hoặc fingerprint của preparation. Parser không tự kết nối mạng. Không sinh title/author/citation key để thay cho reference thiếu.

## Dùng bản hợp nhất trên Colab

Checkout nhánh `fix/m2-parser-quality-pilot` đã có phần sửa của nhóm và local được hợp nhất. Nếu checkout sạch, cập nhật bằng fast-forward; nếu có sửa local, đối chiếu và tích hợp diff trước, giữ công việc của nhóm. Không reset checkout. Sau khi cập nhật parser, restart runtime/kernel rồi chạy lại M2; chỉ xuất tables của run cũ sẽ không áp dụng parser mới.

Notebook để `BIBLIOGRAPHY_RECOVERY_PATH = None` theo mặc định. Muốn dùng recovery phải tải bundle riêng đã xác minh, truyền đúng `manifest.json`. Bundle dữ liệu không nằm trong Git; không dùng các patch/bundle local cũ thay cho source trên nhánh hiện tại.

## Gói đã kiểm trên snapshot của hai ZIP

`data/m2_reaudit_20261108/recovery-bundle-final/manifest.json` chứa 23 version có bibliography gốc, kèm archive, checksum và fingerprint bản thảo. Chỉ sử dụng khi `.tex/.bib` trong archive trùng từng byte với preparation. Cần chuyển **cả thư mục** gói sang Colab, giữ nguyên cấu trúc đường dẫn tương đối.

Trong cell cấu hình của `src/notebooks/milestone2_legacy.ipynb`, đặt sau khi upload/unzip gói:

```python
from pathlib import Path
BIBLIOGRAPHY_RECOVERY_PATH = Path('/content/recovery-bundle-final/manifest.json')
```

Mặc định là `None`, chỉ dùng dữ liệu preparation. Khi chạy lại, cần nạp source sửa mới và chạy M2; xuất tables của run cũ không áp dụng parser mới. Cập nhật nhánh và restart kernel để dùng bản hợp nhất.

## Tải thêm source gốc để recovery

Từ root repository đã có bản sửa:

```sh
python -m src.parsing.recovery_fetch \
  --raw /content/raw \
  --cache /content/original-source-cache \
  --output /content/recovery-bundle-new \
  --limit 25
```

Đường dẫn `--raw` phải trỏ tới root corpus preparation có `manifest.json`, `inventory.csv`, receipt và sources; không phải thư mục ZIP transport. `--output` phải là thư mục mới, nằm ngoài raw. Cache được giữ lại cho các lượt sau; gói đã tạo nên giữ bất biến để kết quả/checkpoint tái lập được.

Downloader dùng một kết nối, cách nhau ít nhất 3,2 giây giữa các request, lưu phần tải dở kèm checksum. Nó dừng lượt khi gặp HTTP 403/429, ghi `download_report.json`; cần chờ theo `Retry-After` rồi thực hiện lượt khác. Không tự lặp vượt rate limit. Nếu source gốc đã tải đủ thì chỉ dựng gói offline:

```sh
python -m src.parsing.recovery_fetch \
  --raw /content/raw \
  --cache /content/original-source-cache \
  --output /content/recovery-bundle-offline \
  --offline
```

Khi TeX gọi trực tiếp `.bbl`, M2 lấy đúng đường dẫn đã khai báo trong archive xác minh. Khi thiếu `.bib`, M2 có thể dùng `.bbl` cùng tên với root để bù các key thiếu và ghi cảnh báo về phần chưa khôi phục được từ cơ sở dữ liệu gốc. Root override lấy từ `00README.json` khi có đúng một `toplevel` hợp lệ. Các source không có bibliography phù hợp, không khớp bản thảo hoặc không tải được vẫn cần xử lý riêng.

Thêm `--dependencies` vào lệnh tải khi cần ưu tiên version có lỗi tìm root hoặc include. Gói recovery mới có thể chứa `.inc`, `.sty`, `.cls`, `.fd`, `.def` và `.clo` từ archive đã xác minh. M2 dùng các tệp này để kiểm bằng chứng tồn tại và giải quyết include tường minh. M2 phân tích tĩnh nên các package và class tùy chỉnh có mã thực thi vẫn cần được kiểm riêng.

Thêm `--version 2606.15889v1` để chỉ thử tải đúng version đó. Có thể lặp `--version` để chọn vài version cụ thể. Chế độ này bỏ bước tìm ứng viên bằng gather. Nó vẫn kiểm receipt, archive và fingerprint trước khi đưa dữ liệu vào bundle.

Khi chạy thử trên Colab, giữ `RUN_BENCHMARK = False` và đặt `PAPERS_THIS_RUN` bằng số bài muốn xử lý trong lượt đó, chẳng hạn `10`. Giữ `BACKUP_ENABLED = True` để notebook nối tiến độ từ bản backup đã xác minh. Parser mới có chữ ký code và revision chuẩn hóa mới, nên output cũ cần parse lại trước khi dùng làm kết quả của bản mới.

## Kiểm tra provenance

`BIBLIOGRAPHY_RECOVERED` ghi original member path, SHA và manifest recovery. `SourceSpan` trỏ tới member path gốc, có thể tra trong archive/gói recovery thay vì tìm trong raw whitelist. Checkpoint signature bao gồm digest manifest; parser kiểm cả checksum artifact và nội dung archive. Profile của run/backup lưu manifest recovery để truy nguyên cấu hình. Giữ gói recovery cùng các artifact để kiểm source bytes sau này.

## Phạm vi hỗ trợ LaTeX

Bộ đọc hỗ trợ thêm các grammar được kiểm: acronym lần đầu/lần sau, dạng số nhiều khai báo tường minh, quantity/unit, custom unit khai báo, math wrappers/aliases có bằng chứng cấu trúc, multicite với note, một số metadata/float/box và nhánh điều kiện tĩnh. Macro tái định nghĩa, scope động, unit chưa biết hoặc condition phụ thuộc engine/package chưa chứng minh vẫn có diagnostic. Đây là bộ phân tích tĩnh có giới hạn, không thực thi toàn bộ TeX hoặc bỏ kiểm tra để tăng tỷ lệ pass.

Tham chiếu grammar: [acronym manual](https://tug.ctan.org/macros/latex/contrib/acronym/acronym.pdf), [siunitx manual](https://tug.ctan.org/macros/latex/contrib/siunitx/siunitx.pdf), [physics manual](https://tug.ctan.org/macros/latex2e/contrib/physics/physics.pdf). `\qty` trong công thức được bảo vệ theo ngữ cảnh toán, tránh đọc nhầm sang quantity/unit trong prose.
