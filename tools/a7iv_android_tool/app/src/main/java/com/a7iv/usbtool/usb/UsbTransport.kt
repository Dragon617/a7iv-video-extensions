package com.a7iv.usbtool.usb

import android.hardware.usb.UsbConstants
import android.hardware.usb.UsbDevice
import android.hardware.usb.UsbDeviceConnection
import android.hardware.usb.UsbEndpoint
import android.hardware.usb.UsbInterface
import android.hardware.usb.UsbManager
import java.io.Closeable
import java.io.IOException
import kotlin.math.min

class UsbTransferException(message: String, cause: Throwable? = null) : IOException(message, cause)

/**
 * Low-level USB bulk + vendor-control abstraction.
 * Keeps protocol logic 100% unit-testable on JVM without Android hardware.
 */
interface UsbTransport : Closeable {
    val vendorId: Int
    val productId: Int
    val serialNumber: String?

    fun bulkRead(length: Int, timeoutMs: Int = 5000): ByteArray
    fun bulkWrite(data: ByteArray, timeoutMs: Int = 5000): Int
    fun vendorControlOut(request: Int, value: Int, index: Int, data: ByteArray = ByteArray(0), timeoutMs: Int = 5000)
}

/**
 * Android USB Host implementation using UsbDeviceConnection.
 *
 * Key Android quirk handled:
 * - Linux usbfs on Android caps single bulk transfers at 16 KB (16384 B) on many devices.
 *   Every bulkWrite() is split into <= 16384 B pieces automatically.
 * - claimInterface(intf, true) detaches Android's kernel usb-storage driver cleanly without root.
 */
class AndroidUsbTransport(
    private val device: UsbDevice,
    private val connection: UsbDeviceConnection,
    private val usbInterface: UsbInterface,
    private val bulkIn: UsbEndpoint,
    private val bulkOut: UsbEndpoint,
) : UsbTransport {

    companion object {
        const val SONY_VID = 0x054C
        const val MSC_PID_M4 = 0x0DA5
        const val SERVICE_PID_M4 = 0x0336
        const val SERVICE_PID_LEGACY = 0x02A9
        const val MAX_ANDROID_BULK_WRITE = 16384

        fun open(usbManager: UsbManager, device: UsbDevice): AndroidUsbTransport {
            val intf = (0 until device.interfaceCount)
                .map { device.getInterface(it) }
                .firstOrNull { findBulkEndpoints(it) != null }
                ?: throw UsbTransferException("No USB interface with bulk IN/OUT endpoints on ${formatVidPid(device)}")

            val (epIn, epOut) = findBulkEndpoints(intf)!!
            val conn = usbManager.openDevice(device)
                ?: throw UsbTransferException("UsbManager.openDevice failed for ${formatVidPid(device)} (permission missing or device disconnected)")

            if (!conn.claimInterface(intf, true)) {
                conn.close()
                throw UsbTransferException("Failed to claim USB interface ${intf.id} on ${formatVidPid(device)}")
            }
            return AndroidUsbTransport(device, conn, intf, epIn, epOut)
        }

        private fun findBulkEndpoints(intf: UsbInterface): Pair<UsbEndpoint, UsbEndpoint>? {
            var epIn: UsbEndpoint? = null
            var epOut: UsbEndpoint? = null
            for (i in 0 until intf.endpointCount) {
                val ep = intf.getEndpoint(i)
                if (ep.type == UsbConstants.USB_ENDPOINT_XFER_BULK) {
                    if (ep.direction == UsbConstants.USB_DIR_IN && epIn == null) epIn = ep
                    if (ep.direction == UsbConstants.USB_DIR_OUT && epOut == null) epOut = ep
                }
            }
            return if (epIn != null && epOut != null) Pair(epIn, epOut) else null
        }

        fun formatVidPid(device: UsbDevice): String =
            String.format("%04X:%04X", device.vendorId, device.productId)
    }

    override val vendorId: Int get() = device.vendorId
    override val productId: Int get() = device.productId
    override val serialNumber: String?
        get() = try {
            connection.serial
        } catch (_: Throwable) {
            null
        }

    override fun bulkRead(length: Int, timeoutMs: Int): ByteArray {
        if (length <= 0) return ByteArray(0)
        val buf = ByteArray(length)
        val n = connection.bulkTransfer(bulkIn, buf, length, timeoutMs)
        if (n < 0) {
            throw UsbTransferException("USB bulk IN failed (rc=$n, want=$length, timeout=${timeoutMs}ms)")
        }
        if (n == 0) return ByteArray(0) // Zero-length packet (ZLP)
        return if (n == length) buf else buf.copyOf(n)
    }

    override fun bulkWrite(data: ByteArray, timeoutMs: Int): Int {
        var sent = 0
        while (sent < data.size) {
            val chunkLen = min(MAX_ANDROID_BULK_WRITE, data.size - sent)
            val chunk = if (sent == 0 && chunkLen == data.size) {
                data
            } else {
                data.copyOfRange(sent, sent + chunkLen)
            }
            val n = connection.bulkTransfer(bulkOut, chunk, chunkLen, timeoutMs)
            if (n < 0) {
                throw UsbTransferException("USB bulk OUT failed (rc=$n, sent=$sent/${data.size}, chunk=$chunkLen)")
            }
            if (n == 0) {
                throw UsbTransferException("USB bulk OUT returned 0 bytes at offset $sent/${data.size}")
            }
            sent += n
        }
        return sent
    }

    override fun vendorControlOut(request: Int, value: Int, index: Int, data: ByteArray, timeoutMs: Int) {
        // bmRequestType = 0x43 (Host-to-Device | Vendor | Other) matching Sony Senser spec
        val rc = connection.controlTransfer(0x43, request, value, index, data, data.size, timeoutMs)
        if (rc < 0) {
            throw UsbTransferException(
                String.format(
                    "USB vendor control OUT failed (req=0x%02X, val=0x%04X, idx=0x%04X, rc=%d)",
                    request, value, index, rc
                )
            )
        }
    }

    override fun close() {
        try {
            connection.releaseInterface(usbInterface)
        } catch (_: Throwable) {
        }
        try {
            connection.close()
        } catch (_: Throwable) {
        }
    }
}
