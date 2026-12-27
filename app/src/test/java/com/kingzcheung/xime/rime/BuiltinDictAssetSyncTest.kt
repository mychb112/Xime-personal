package com.kingzcheung.xime.rime

import android.content.Context
import android.content.res.AssetManager
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.mockito.kotlin.any
import org.mockito.kotlin.doReturn
import org.mockito.kotlin.mock
import org.mockito.kotlin.whenever
import java.io.ByteArrayInputStream
import java.io.File

/**
 * 升级安装后内置词库同步：assets 中变动的 *.dict.yaml 覆盖到 rime 目录，
 * 相同内容不动，同版本只比对一次，非词库文件不碰。
 */
class BuiltinDictAssetSyncTest {

    private val oldDict = "name: pinyin_simp\n旧词库\n"
    private val newDict = "name: pinyin_simp\n新词库\n"
    private val extraDict = "name: pinyin_simp_ext\n扩展\n"

    private fun contextWith(assets: Map<String, String>): Context {
        val am = mock<AssetManager>()
        whenever(am.list("rime")).thenReturn(assets.keys.map { it.removePrefix("rime/") }.toTypedArray())
        whenever(am.open(any())).thenAnswer { invocation ->
            val path = invocation.getArgument<String>(0)
            ByteArrayInputStream((assets[path] ?: error("unexpected asset: $path")).toByteArray(Charsets.UTF_8))
        }
        return mock<Context> { on { getAssets() } doReturn am }
    }

    private fun tempDir(): File = File.createTempFile("dict_sync", "").apply {
        delete()
        mkdirs()
    }

    @Test
    fun `upgraded dict asset overwrites stale user copy`() {
        val context = contextWith(
            mapOf("rime/pinyin_simp.dict.yaml" to newDict, "rime/pinyin_simp_ext.dict.yaml" to extraDict)
        )
        val dir = tempDir()
        try {
            File(dir, "pinyin_simp.dict.yaml").writeText(oldDict, Charsets.UTF_8)
            File(dir, "pinyin_simp_ext.dict.yaml").writeText(extraDict, Charsets.UTF_8)

            val copied = RimeConfigHelper.ensureBuiltinDictAssets(context, dir)

            assertEquals(1, copied)
            assertEquals(newDict, File(dir, "pinyin_simp.dict.yaml").readText(Charsets.UTF_8))
            assertEquals(extraDict, File(dir, "pinyin_simp_ext.dict.yaml").readText(Charsets.UTF_8))
            assertTrue(File(dir, ".builtin-dict-version").isFile)
        } finally {
            dir.deleteRecursively()
        }
    }

    @Test
    fun `identical dict assets leave files untouched`() {
        val context = contextWith(mapOf("rime/pinyin_simp.dict.yaml" to oldDict))
        val dir = tempDir()
        try {
            File(dir, "pinyin_simp.dict.yaml").writeText(oldDict, Charsets.UTF_8)

            val copied = RimeConfigHelper.ensureBuiltinDictAssets(context, dir)

            assertEquals(0, copied)
            assertTrue(File(dir, ".builtin-dict-version").isFile)
        } finally {
            dir.deleteRecursively()
        }
    }

    @Test
    fun `same version marker skips re-comparison`() {
        val context = contextWith(mapOf("rime/pinyin_simp.dict.yaml" to newDict))
        val dir = tempDir()
        try {
            // 已经同步过当前版本（标记就是当前 versionCode），即使文件内容不同也不再动
            File(dir, "pinyin_simp.dict.yaml").writeText(oldDict, Charsets.UTF_8)
            File(dir, ".builtin-dict-version").writeText(
                com.kingzcheung.xime.BuildConfig.VERSION_CODE.toString(), Charsets.UTF_8,
            )

            val copied = RimeConfigHelper.ensureBuiltinDictAssets(context, dir)

            assertEquals(0, copied)
            assertEquals(oldDict, File(dir, "pinyin_simp.dict.yaml").readText(Charsets.UTF_8))
        } finally {
            dir.deleteRecursively()
        }
    }

    @Test
    fun `non dict assets are ignored`() {
        val context = contextWith(
            mapOf(
                "rime/cmg1426AM.schema.yaml" to "schema: x",
                "rime/default.custom.yaml" to "patch: {}",
            )
        )
        val dir = tempDir()
        try {
            val copied = RimeConfigHelper.ensureBuiltinDictAssets(context, dir)
            assertEquals(0, copied)
            assertFalse(File(dir, "cmg1426AM.schema.yaml").exists())
            assertFalse(File(dir, "default.custom.yaml").exists())
        } finally {
            dir.deleteRecursively()
        }
    }
}
