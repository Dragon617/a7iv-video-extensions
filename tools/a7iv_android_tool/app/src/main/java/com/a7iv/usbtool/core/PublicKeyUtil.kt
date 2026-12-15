package com.a7iv.usbtool.core

import com.a7iv.usbtool.usb.SenserCrypto
import java.io.ByteArrayOutputStream
import java.math.BigInteger
import java.security.KeyFactory
import java.security.interfaces.RSAPublicKey
import java.security.spec.RSAPublicKeySpec
import java.security.spec.X509EncodedKeySpec
import java.util.Base64

data class NormalizedRsaPublicKey(
    val normalizedPem: ByteArray,
    val derBytes: ByteArray,
    val derSha256: String,
    val pemSha256: String,
    val bitLength: Int,
)

/**
 * Parses and normalizes RSA-2048 PEM public keys (supports X.509 SPKI PUBLIC KEY and PKCS#1 RSA PUBLIC KEY).
 * Matches a7iv/patching.py DER SHA-256 fingerprint calculation exactly.
 */
object PublicKeyUtil {
    const val OFFICIAL_SONY_DER_SHA256 = "be79b3323d7d92dff52175fc6d12825d73cfc68c32e4fcbca5c7d36fc04bdf10"
    const val OFFICIAL_SONY_PEM_SHA256 = "8281413b5607446939613e07d020b2c7d8ee2371349099de56bc8288f7be0a43"

    fun parseRsa2048Pem(pemBytes: ByteArray): NormalizedRsaPublicKey {
        val text = pemBytes.toString(Charsets.UTF_8).trim()
        val isSpki = text.contains("-----BEGIN PUBLIC KEY-----") && text.contains("-----END PUBLIC KEY-----")
        val isPkcs1 = text.contains("-----BEGIN RSA PUBLIC KEY-----") && text.contains("-----END RSA PUBLIC KEY-----")
        require(isSpki || isPkcs1) {
            "仅支持标准 PEM 格式 RSA 公钥（BEGIN PUBLIC KEY 或 BEGIN RSA PUBLIC KEY）"
        }

        val b64 = text.lines()
            .filter { !it.startsWith("-----") && it.isNotBlank() }
            .joinToString("")
            .replace("\\s+".toRegex(), "")
        val rawDer = Base64.getDecoder().decode(b64)

        val rsaKey: RSAPublicKey = if (isSpki) {
            val kf = KeyFactory.getInstance("RSA")
            val key = kf.generatePublic(X509EncodedKeySpec(rawDer))
            require(key is RSAPublicKey) { "提供的公钥不是 RSA 公钥" }
            key
        } else {
            parsePkcs1RsaPublicKey(rawDer)
        }

        val bitLen = rsaKey.modulus.bitLength()
        require(bitLen == 2048) { "仅支持 RSA-2048 公钥，当前密钥位数: $bitLen" }

        val canonicalDer = rsaKey.encoded
        val b64Out = Base64.getEncoder().encodeToString(canonicalDer)
        val sb = StringBuilder()
        sb.append("-----BEGIN PUBLIC KEY-----\n")
        var idx = 0
        while (idx < b64Out.length) {
            val end = minOf(idx + 64, b64Out.length)
            sb.append(b64Out, idx, end).append('\n')
            idx = end
        }
        sb.append("-----END PUBLIC KEY-----\n")
        val normPem = sb.toString().toByteArray(Charsets.US_ASCII)

        return NormalizedRsaPublicKey(
            normalizedPem = normPem,
            derBytes = canonicalDer,
            derSha256 = SenserCrypto.sha256Hex(canonicalDer),
            pemSha256 = SenserCrypto.sha256Hex(normPem),
            bitLength = bitLen,
        )
    }

    private fun parsePkcs1RsaPublicKey(der: ByteArray): RSAPublicKey {
        var pos = 0
        fun readLen(): Int {
            val b = der[pos++].toInt() and 0xFF
            if (b < 0x80) return b
            val count = b and 0x7F
            require(count in 1..4) { "非法 DER 长度编码" }
            var len = 0
            repeat(count) { len = (len shl 8) or (der[pos++].toInt() and 0xFF) }
            return len
        }
        require(der.isNotEmpty() && der[pos++].toInt() == 0x30) { "PKCS#1 公钥缺少 SEQUENCE 头" }
        val seqLen = readLen()
        require(pos + seqLen == der.size) { "PKCS#1 公钥长度不匹配" }
        require(der[pos++].toInt() == 0x02) { "PKCS#1 公钥缺少 modulus INTEGER" }
        val modLen = readLen()
        val modulus = BigInteger(1, der.copyOfRange(pos, pos + modLen))
        pos += modLen
        require(der[pos++].toInt() == 0x02) { "PKCS#1 公钥缺少 exponent INTEGER" }
        val expLen = readLen()
        val exponent = BigInteger(1, der.copyOfRange(pos, pos + expLen))
        pos += expLen
        require(pos == der.size) { "PKCS#1 公钥尾部多余字节" }
        val kf = KeyFactory.getInstance("RSA")
        return kf.generatePublic(RSAPublicKeySpec(modulus, exponent)) as RSAPublicKey
    }
}
