package com.a7iv.usbtool.core

import java.io.File

/**
 * Abstraction over SquashFS v4 gzip initrd reading and deterministic repacking.
 * On Android, backed by NDK liba7iv_sqfs.so (squashfs-tools-ng + zlib).
 */
interface SquashFsBridge {
    fun readFiles(initrdFile: File, relativePaths: List<String>): Map<String, ByteArray>
    fun patchInitrd(srcInitrd: File, dstInitrd: File, replacements: Map<String, ByteArray>)
}

object SquashFsNative : SquashFsBridge {
    init {
        System.loadLibrary("a7iv_sqfs")
    }

    @JvmStatic
    private external fun nativeReadFiles(initrdPath: String, paths: Array<String>): Array<ByteArray?>?

    @JvmStatic
    private external fun nativePatchInitrd(
        srcPath: String,
        dstPath: String,
        replacePaths: Array<String>,
        replaceData: Array<ByteArray>,
    ): String?

    override fun readFiles(initrdFile: File, relativePaths: List<String>): Map<String, ByteArray> {
        val arr = nativeReadFiles(initrdFile.absolutePath, relativePaths.toTypedArray())
            ?: throw IllegalStateException("SquashFS 读取失败: ${initrdFile.name}（可能不是有效的 v4 gzip initrd）")
        val result = linkedMapOf<String, ByteArray>()
        for (i in relativePaths.indices) {
            val bytes = arr[i] ?: throw IllegalStateException("initrd 中缺少必需文件: ${relativePaths[i]}")
            result[relativePaths[i]] = bytes
        }
        return result
    }

    override fun patchInitrd(srcInitrd: File, dstInitrd: File, replacements: Map<String, ByteArray>) {
        val paths = replacements.keys.toTypedArray()
        val data = paths.map { replacements.getValue(it) }.toTypedArray()
        val err = nativePatchInitrd(srcInitrd.absolutePath, dstInitrd.absolutePath, paths, data)
        if (err != null) {
            throw IllegalStateException("SquashFS 重封或回读校验失败: $err")
        }
    }
}
