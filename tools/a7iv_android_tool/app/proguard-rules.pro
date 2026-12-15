# Keep JNI bridge class and native methods verbatim for liba7iv_sqfs.so
-keep class com.a7iv.usbtool.core.SquashFsNative {
    public static native <methods>;
    native <methods>;
    *;
}
-keepclasseswithmembernames,includedescriptorclasses class * {
    native <methods>;
}

# Keep Android entry points referenced from AndroidManifest.xml
-keep class com.a7iv.usbtool.MainActivity { *; }
-keep class com.a7iv.usbtool.service.UsbTaskService { *; }
