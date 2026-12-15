#include <jni.h>
#include <stdlib.h>
#include <string.h>
#include "sqfs_core.h"

JNIEXPORT jobjectArray JNICALL
Java_com_a7iv_usbtool_core_SquashFsNative_nativeReadFiles(
    JNIEnv *env,
    jobject thiz,
    jstring jInitrdPath,
    jobjectArray jPaths
) {
    (void)thiz;
    const char *initrdPath = (*env)->GetStringUTFChars(env, jInitrdPath, NULL);
    if (!initrdPath) return NULL;

    jsize count = (*env)->GetArrayLength(env, jPaths);
    jclass byteArrClass = (*env)->FindClass(env, "[B");
    jobjectArray result = (*env)->NewObjectArray(env, count, byteArrClass, NULL);
    if (!result) {
        (*env)->ReleaseStringUTFChars(env, jInitrdPath, initrdPath);
        return NULL;
    }

    char err[256] = {0};
    for (jsize i = 0; i < count; i++) {
        jstring jPath = (jstring)(*env)->GetObjectArrayElement(env, jPaths, i);
        const char *relPath = (*env)->GetStringUTFChars(env, jPath, NULL);
        uint8_t *buf = NULL;
        size_t len = 0;
        int rc = a7iv_sqfs_read_file(initrdPath, relPath, &buf, &len, err, sizeof(err));
        (*env)->ReleaseStringUTFChars(env, jPath, relPath);
        (*env)->DeleteLocalRef(env, jPath);
        if (rc == 0 && buf != NULL) {
            jbyteArray arr = (*env)->NewByteArray(env, (jsize)len);
            if (arr) {
                (*env)->SetByteArrayRegion(env, arr, 0, (jsize)len, (const jbyte *)buf);
                (*env)->SetObjectArrayElement(env, result, i, arr);
                (*env)->DeleteLocalRef(env, arr);
            }
            free(buf);
        }
    }

    (*env)->ReleaseStringUTFChars(env, jInitrdPath, initrdPath);
    return result;
}

JNIEXPORT jstring JNICALL
Java_com_a7iv_usbtool_core_SquashFsNative_nativePatchInitrd(
    JNIEnv *env,
    jobject thiz,
    jstring jSrcPath,
    jstring jDstPath,
    jobjectArray jReplacePaths,
    jobjectArray jReplaceData
) {
    (void)thiz;
    const char *srcPath = (*env)->GetStringUTFChars(env, jSrcPath, NULL);
    const char *dstPath = (*env)->GetStringUTFChars(env, jDstPath, NULL);
    jsize count = (*env)->GetArrayLength(env, jReplacePaths);

    const char **paths = (const char **)calloc((size_t)(count ? count : 1), sizeof(char *));
    const uint8_t **dataPtrs = (const uint8_t **)calloc((size_t)(count ? count : 1), sizeof(uint8_t *));
    size_t *lens = (size_t *)calloc((size_t)(count ? count : 1), sizeof(size_t));
    jstring *jStrRefs = (jstring *)calloc((size_t)(count ? count : 1), sizeof(jstring));
    jbyteArray *jArrRefs = (jbyteArray *)calloc((size_t)(count ? count : 1), sizeof(jbyteArray));

    for (jsize i = 0; i < count; i++) {
        jStrRefs[i] = (jstring)(*env)->GetObjectArrayElement(env, jReplacePaths, i);
        paths[i] = (*env)->GetStringUTFChars(env, jStrRefs[i], NULL);
        jArrRefs[i] = (jbyteArray)(*env)->GetObjectArrayElement(env, jReplaceData, i);
        lens[i] = (size_t)(*env)->GetArrayLength(env, jArrRefs[i]);
        dataPtrs[i] = (const uint8_t *)(*env)->GetByteArrayElements(env, jArrRefs[i], NULL);
    }

    char err[512] = {0};
    int rc = a7iv_sqfs_patch_initrd(srcPath, dstPath, paths, dataPtrs, lens, (size_t)count, err, sizeof(err));

    for (jsize i = 0; i < count; i++) {
        (*env)->ReleaseByteArrayElements(env, jArrRefs[i], (jbyte *)dataPtrs[i], JNI_ABORT);
        (*env)->ReleaseStringUTFChars(env, jStrRefs[i], paths[i]);
        (*env)->DeleteLocalRef(env, jArrRefs[i]);
        (*env)->DeleteLocalRef(env, jStrRefs[i]);
    }
    free(paths);
    free(dataPtrs);
    free(lens);
    free(jStrRefs);
    free(jArrRefs);
    (*env)->ReleaseStringUTFChars(env, jSrcPath, srcPath);
    (*env)->ReleaseStringUTFChars(env, jDstPath, dstPath);

    return (rc == 0) ? NULL : (*env)->NewStringUTF(env, err[0] ? err : "unknown squashfs error");
}
