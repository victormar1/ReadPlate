"""Geometry-aware preview. All coordinates refer to the displayed result."""

from PyQt5.QtCore import QRectF, QSize, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QPainter, QPen, QPixmap
from PyQt5.QtWidgets import QLabel, QSizePolicy

from readplate.settings import region_parts
from studio.language import ui


class Preview(QLabel):
    hovered = pyqtSignal(str)
    picked = pyqtSignal(int, int)

    def __init__(self):
        super().__init__()
        self.setObjectName("paper")
        self.setAlignment(Qt.AlignCenter)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.setMinimumSize(250, 140)
        self.setMouseTracking(True)
        self.image = QPixmap()
        self.cursor_pos = self.origin = None
        self.coords = {}
        self.rows = []
        self.depth = []
        self.loupe = False

    def set_image(self, path=None, report=None, rows=None):
        self.cursor_pos = self.origin = None
        self.image = QPixmap(str(path)) if path else QPixmap()
        self.rows, self.depth, self.coords = rows or [], [], {}
        if report and path and report.get("preflight", {}).get("x1"):
            self.coords = report["preflight"]
            self.chrom, self.start, self.end = region_parts(report.get("zoom") or report["region"])
            _, parent, _ = region_parts(report["region"])
            with (path.parent / "depth.tsv").open() as tsv:
                next(tsv)
                self.depth = [int(line.strip().split("\t")[-1]) for line in tsv][
                    self.start - parent : self.end - parent + 1
                ]
                if len(self.depth) != self.end - self.start + 1:
                    self.coords = {}
        self.setCursor(Qt.CrossCursor if self.coords else Qt.ArrowCursor)
        self.rescale()

    def rescale(self):
        if self.image.isNull():
            if not self.text():
                self.setText(ui("Drop a BAM or CRAM, enter a region and render the preview."))
            self.setWordWrap(True)
        else:
            scale = self.devicePixelRatioF()
            pix = self.image.scaled(
                (self.size() - QSize(28, 28)) * scale, Qt.KeepAspectRatio, Qt.SmoothTransformation
            )
            pix.setDevicePixelRatio(scale)
            self.setPixmap(pix)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.rescale()

    def image_rect(self):
        pix = self.pixmap()
        w, h = pix.width() / pix.devicePixelRatioF(), pix.height() / pix.devicePixelRatioF()
        return QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)

    def locate(self, point):
        if not self.coords or self.image.isNull():
            return None
        rect = self.image_rect()
        x = (point.x() - rect.left()) / rect.width()
        y = (point.y() - rect.top()) / rect.height()
        c = self.coords
        if not (c["x0"] <= x <= c["x1"] and 0 <= y <= 1):
            return None
        pos = min(
            self.end, self.start + int((x - c["x0"]) / (c["x1"] - c["x0"]) * (self.end - self.start + 1))
        )
        line = int((y - c["y0"]) / (c["y1"] - c["y0"]) * c["nlines"]) if y >= c["y0"] else -1
        return pos, line

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.locate(event.pos()):
            self.origin = event.pos()

    def mouseReleaseEvent(self, event):
        if self.origin is not None:
            start, end = self.locate(self.origin), self.locate(event.pos())
            self.origin = None
            if start and end:
                self.picked.emit(*sorted((start[0], end[0])))
            self.update()

    def mouseMoveEvent(self, event):
        pos = self.locate(event.pos())
        if pos:
            self.cursor_pos = event.pos()
            base, line = pos
            msg = f"{self.chrom}  {base:,}    ·    {self.depth[base - self.start]}×"
            if self.origin and self.locate(self.origin):
                msg += ui("    ·    {} bp selected", abs(self.locate(self.origin)[0] - base) + 1)
            elif 0 <= line < len(self.rows):
                r = self.rows[line]
                group = "HP" + str(r["hp"]) if r["hp"] else ui("Unphased")
                op = ui("outside read")
                for key, tag in (
                    ("blocks", ui("aligned")),
                    ("full_dels", "D"),
                    ("full_skips", "N"),
                    ("full_splits", ui("split read")),
                    ("clips", ui("projected clip")),
                ):
                    for a, b, *_ in r.get(key, []):
                        if a < base <= b:
                            op = ui("{} · {} bp", tag, b - a) if key != "blocks" else tag
                            break
                mq = r.get("mapq", "?")
                msg += f"    ·    {group}    {r.get('ps', '')}    ·    MAPQ {ui('n/a') if mq == 255 else mq}   ·   {op}"
                if cigar := r.get("cigar"):
                    msg += "   ·   " + (cigar if len(cigar) <= 35 else cigar[:32] + "…")
            self.hovered.emit(msg)
        else:
            self.cursor_pos = None
            self.hovered.emit("")
        self.update()

    def leaveEvent(self, event):
        self.cursor_pos = None
        self.hovered.emit("")
        self.update()

    def paintEvent(self, event):
        if self.image.isNull():
            super().paintEvent(event)
            return
        painter = QPainter(self)
        # Keep the manuscript page white even when the PNG has a transparent background.
        # The selection, cursor and loupe live only on this widget, outside the export.
        rect = self.image_rect()
        painter.fillRect(self.rect(), QColor("#15181a"))
        painter.setPen(QPen(QColor("#3a4042"), 1))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
        painter.fillRect(rect.adjusted(-5, -5, 5, 5), Qt.white)
        painter.drawPixmap(rect.topLeft(), self.pixmap())
        if self.cursor_pos is None or not self.coords:
            painter.end()
            return
        point = self.cursor_pos
        lime = QColor("#c2fb50")
        graphite = QColor("#101214")
        if self.origin:
            painter.fillRect(
                QRectF(self.origin.x(), rect.y(), point.x() - self.origin.x(), rect.height()).normalized(),
                QColor(194, 251, 80, 72),
            )
            painter.setPen(QPen(graphite, 1))
            painter.drawLine(self.origin.x(), int(rect.top()), self.origin.x(), int(rect.bottom()))
        painter.setPen(QPen(graphite, 1, Qt.DashLine))
        painter.drawLine(point.x(), int(rect.top()), point.x(), int(rect.bottom()))
        painter.fillRect(QRectF(point.x() - 3, rect.top() - 11, 7, 5), lime)
        painter.fillRect(QRectF(point.x() - 3, rect.bottom() + 6, 7, 5), lime)
        if self.loupe:
            x = (point.x() - rect.x()) * self.image.width() / rect.width()
            y = (point.y() - rect.y()) * self.image.height() / rect.height()
            view = QRectF(self.width() - 225 if point.x() < self.width() / 2 else 15, 14, 210, 120)
            painter.fillRect(view.adjusted(-4, -4, 4, 4), graphite)
            painter.fillRect(view, Qt.white)
            painter.drawPixmap(view, self.image, QRectF(x - 105, y - 60, 210, 120))
            painter.drawLine(int(view.center().x()), 14, int(view.center().x()), 134)
            painter.setPen(QPen(lime, 1))
            painter.drawRect(view.adjusted(-4, -4, 4, 4))
        painter.end()
