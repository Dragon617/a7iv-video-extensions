package com.a7iv.usbtool.core

/**
 * ILCE-7M4 report version encoding stored in /setting/updater/dat4 (2 bytes BCD):
 *   byte[0] = BCD(minor), e.g. 0x02 for .02
 *   byte[1] = major (0..9), e.g. 0x06 for 6.xx
 * Examples: 6.02 -> 02 06, 6.01 -> 01 06, 0.00 -> 00 00.
 */
object VersionBcd {
    private val VERSION_REGEX = Regex("^[0-9]\\.[0-9]{2}$")

    fun decode(raw: ByteArray): String {
        require(raw.size == 2) { "dat4 长度必须为 2 字节，实际为 ${raw.size}" }
        val b0 = raw[0].toInt() and 0xFF
        val b1 = raw[1].toInt() and 0xFF
        val lo0 = b0 and 0x0F
        val hi0 = b0 ushr 4
        val lo1 = b1 and 0x0F
        val hi1 = b1 ushr 4
        require(lo0 <= 9 && hi0 <= 9 && lo1 <= 9 && hi1 == 0) {
            String.format("dat4 包含非法 BCD 字节: %02X %02X", b0, b1)
        }
        val minor = hi0 * 10 + lo0
        val major = lo1
        return String.format("%d.%02d", major, minor)
    }

    fun encode(version: String): ByteArray {
        val trimmed = version.trim()
        require(VERSION_REGEX.matches(trimmed)) {
            "版本号格式必须为 X.YY（主版本 0~9，如 6.01、6.02、0.00）"
        }
        val parts = trimmed.split(".")
        val major = parts[0].toInt()
        val minor = parts[1].toInt()
        val encoded = byteArrayOf(
            (((minor / 10) shl 4) or (minor % 10)).toByte(),
            major.toByte()
        )
        check(decode(encoded) == trimmed) { "BCD 往返校验失败" }
        return encoded
    }

    fun toHex(raw: ByteArray): String = raw.joinToString(" ") { String.format("%02X", it.toInt() and 0xFF) }
}
