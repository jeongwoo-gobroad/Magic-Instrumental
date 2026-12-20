# SPDX-License-Identifier: GPL-3.0-only
"""Read the same bounded Guitar Pro bytes for all candidate character sets."""

import io
import re
from dataclasses import dataclass
from functools import cached_property
from hashlib import sha256
from pathlib import Path

from .gp_navigation import text_navigation

GP_ENCODINGS = ("utf-8", "cp932", "cp949", "cp1252")
GP_EXTENSIONS = {".gp3", ".gp4", ".gp5"}
MAX_GP_BYTES = 16 * 1024 * 1024
_HEADERS = {
    b"FICHIER GUITAR PRO v3.00": 3,
    b"FICHIER GUITAR PRO v4.00": 4,
    b"FICHIER GUITAR PRO v4.06": 4,
    b"FICHIER GUITAR PRO L4.06": 4,
    b"FICHIER GUITAR PRO v5.00": 5,
    b"FICHIER GUITAR PRO v5.10": 5,
    b"CLIPBOARD GUITAR PRO 4.0 [c6]": 4,
    b"CLIPBOARD GP 5.0": 5,
    b"CLIPBOARD GP 5.1": 5,
    b"CLIPBOARD GP 5.2": 5,
}


class GPEncodingError(ValueError):
    """The text cannot be decoded with the requested character set."""


class GPFormatError(ValueError):
    """The extension, header or binary structure is invalid."""


def validate_gp_header(header, suffix):
    suffix = suffix.lower()
    if suffix not in GP_EXTENSIONS:
        raise GPFormatError("Guitar Pro는 .gp3, .gp4, .gp5 확장자만 지원합니다.")
    if len(header) < 31 or not 1 <= header[0] <= 30:
        raise GPFormatError("GP 파일 헤더가 없거나 손상되었습니다. 원본을 확인하세요.")
    version = _HEADERS.get(header[1:1 + header[0]])
    if version is None:
        raise GPFormatError("지원하지 않거나 손상된 GP 파일 헤더입니다. GP3/4/5를 확인하세요.")
    if suffix != f".gp{version}":
        raise GPFormatError(f"확장자({suffix})와 파일 헤더(GP{version})가 일치하지 않습니다.")


@dataclass(frozen=True)
class GPSource:
    song: object
    encoding: str
    digest: str

    @cached_property
    def extra_directions(self):
        return text_navigation(self.song)


def _text_fields(song):
    yield from (song.title, song.subtitle, song.artist, song.album, song.words, song.music)
    yield from song.notice
    yield from (line.lyrics for line in song.lyrics.lines)
    for track in song.tracks:
        yield track.name
        for measure in track.measures:
            for voice in measure.voices:
                for beat in voice.beats:
                    if beat.text:
                        yield beat.text
                    if beat.effect.chord:
                        yield beat.effect.chord.name


def _language_score(song, encoding):
    # 같은 바이트가 일본어 반각 문자와 한글 양쪽으로 읽히기도 한다.
    score = 0
    for text in _text_fields(song):
        if not text or text.isascii():
            continue
        if encoding == "cp1252":
            # 장음 부호나 한글을 서유럽 문자로 읽으면 특수 문자가 연달아 나온다.
            for match in re.finditer(r"[^\x00-\x7f]+", text):
                group = match.group()
                if len(group) > 1:
                    score -= len(group)
                elif group in "©®£€" or group.isalpha() and (
                    ord(group) <= 255 or text[match.end():match.end() + 1].islower()
                ):
                    score += 4
            if re.search(r"[A-Za-z][’‘“”–—][A-Za-z]", text):
                score += 6
            continue
        if encoding == "cp932":
            # 장음이나 탁점이 붙은 반각 가타카나는 한글로도 해석될 수 있다.
            for run in re.findall(r"[ｦ-ﾟ]+", text):
                if len(run) >= 3 and re.search(r"[ｦ-ﾝ][ｰﾞﾟ]", run):
                    score += 2 * len(run)
        for char in text:
            if "ぁ" <= char <= "ヿ":
                score += 6
            elif "가" <= char <= "힣":
                # KS X 1001 밖의 드문 음절은 Shift JIS와 겹치는 경우가 많다.
                score += 5 if char.encode("cp949")[0] >= 0xB0 else 1
            elif "一" <= char <= "鿿":
                score += 3
            elif "｡" <= char <= "ﾟ":
                score += 1
            elif "\ue000" <= char <= "\uf8ff":
                score -= 5
    return score


def _decode_error(error):
    # PyGuitarPro가 파트 안에서 난 오류는 위치를 붙여 다시 던진다.
    while error is not None:
        if isinstance(error, UnicodeDecodeError):
            return True
        error = error.__cause__
    return False


def _parse(data, codec):
    import guitarpro

    try:
        song = guitarpro.parse(io.BytesIO(data), encoding=codec)
    except Exception as error:
        if _decode_error(error):
            return None
        raise GPFormatError(
            "GP 파일 구조를 읽지 못했습니다. 파일이 잘렸거나 손상됐는지 확인하세요."
        ) from error
    if not 1 <= len(song.measureHeaders) <= 2000 or not 1 <= len(song.tracks) <= 64:
        raise GPFormatError("Guitar Pro는 1~2,000마디·1~64트랙까지 지원합니다.")
    return song


def read_source(path, encoding="auto"):
    path = Path(path)
    if encoding != "auto" and encoding not in GP_ENCODINGS:
        raise GPEncodingError("GP 문자 인코딩은 자동, UTF-8, CP932, CP949, CP1252 중 선택하세요.")
    with path.open("rb") as stream:
        data = stream.read(MAX_GP_BYTES + 1)
    if len(data) > MAX_GP_BYTES:
        raise GPFormatError("Guitar Pro 파일은 최대 16 MB까지 지원합니다.")
    validate_gp_header(data[:31], path.suffix)
    digest = sha256(data).hexdigest()
    best, best_score = None, None
    for codec in GP_ENCODINGS if encoding == "auto" else (encoding,):
        song = _parse(data, codec)
        if song is None:
            continue
        if codec == "utf-8" or encoding != "auto":
            return GPSource(song, codec, digest)
        score = _language_score(song, codec)
        if best is None or score > best_score:
            best, best_score = GPSource(song, codec, digest), score
    if best is not None:
        return best
    # 여러 바이트로 된 글자 중간에서 파일이 잘린 경우도 있다.
    # 모든 바이트를 일대일로 읽어 구조만 검사하고 결과는 버린다.
    _parse(data, "latin-1")
    tried = "UTF-8, CP932, CP949, CP1252" if encoding == "auto" else encoding.upper()
    raise GPEncodingError(
        f"GP 문자 인코딩 오류입니다. {tried}로 읽지 못했습니다. "
        "인코딩을 확인하거나 원본 프로그램에서 UTF-8로 다시 저장하세요."
    )
