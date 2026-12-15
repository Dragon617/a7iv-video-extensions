cmake_minimum_required(VERSION 3.22.1)
project(a7iv_sqfs C)

set(CMAKE_C_STANDARD 11)

if(NOT DEFINED SQFS_NG_DIR OR NOT EXISTS "${SQFS_NG_DIR}/lib/sqfs")
    message(FATAL_ERROR "SQFS_NG_DIR must point to squashfs-tools-ng-1.3.2 source tree (got: ${SQFS_NG_DIR})")
endif()

set(SQFS_SOURCES
    # lib/sqfs core + gzip + unix io + dir_reader + block_processor + xattr
    ${SQFS_NG_DIR}/lib/sqfs/block_processor/backend.c
    ${SQFS_NG_DIR}/lib/sqfs/block_processor/block_processor.c
    ${SQFS_NG_DIR}/lib/sqfs/block_processor/frontend.c
    ${SQFS_NG_DIR}/lib/sqfs/block_writer.c
    ${SQFS_NG_DIR}/lib/sqfs/comp/compressor.c
    ${SQFS_NG_DIR}/lib/sqfs/comp/gzip.c
    ${SQFS_NG_DIR}/lib/sqfs/data_reader.c
    ${SQFS_NG_DIR}/lib/sqfs/dir_reader/dir_reader.c
    ${SQFS_NG_DIR}/lib/sqfs/dir_reader/get_path.c
    ${SQFS_NG_DIR}/lib/sqfs/dir_reader/read_tree.c
    ${SQFS_NG_DIR}/lib/sqfs/dir_writer.c
    ${SQFS_NG_DIR}/lib/sqfs/frag_table.c
    ${SQFS_NG_DIR}/lib/sqfs/id_table.c
    ${SQFS_NG_DIR}/lib/sqfs/inode.c
    ${SQFS_NG_DIR}/lib/sqfs/meta_reader.c
    ${SQFS_NG_DIR}/lib/sqfs/meta_writer.c
    ${SQFS_NG_DIR}/lib/sqfs/misc.c
    ${SQFS_NG_DIR}/lib/sqfs/read_inode.c
    ${SQFS_NG_DIR}/lib/sqfs/read_super.c
    ${SQFS_NG_DIR}/lib/sqfs/read_table.c
    ${SQFS_NG_DIR}/lib/sqfs/readdir.c
    ${SQFS_NG_DIR}/lib/sqfs/super.c
    ${SQFS_NG_DIR}/lib/sqfs/unix/io_file.c
    ${SQFS_NG_DIR}/lib/sqfs/write_inode.c
    ${SQFS_NG_DIR}/lib/sqfs/write_super.c
    ${SQFS_NG_DIR}/lib/sqfs/write_table.c
    ${SQFS_NG_DIR}/lib/sqfs/xattr/xattr.c
    ${SQFS_NG_DIR}/lib/sqfs/xattr/xattr_reader.c
    ${SQFS_NG_DIR}/lib/sqfs/xattr/xattr_writer.c
    ${SQFS_NG_DIR}/lib/sqfs/xattr/xattr_writer_flush.c
    ${SQFS_NG_DIR}/lib/sqfs/xattr/xattr_writer_record.c

    # lib/fstree
    ${SQFS_NG_DIR}/lib/fstree/add_by_path.c
    ${SQFS_NG_DIR}/lib/fstree/fstree.c
    ${SQFS_NG_DIR}/lib/fstree/get_by_path.c
    ${SQFS_NG_DIR}/lib/fstree/get_path.c
    ${SQFS_NG_DIR}/lib/fstree/hardlink.c
    ${SQFS_NG_DIR}/lib/fstree/mknode.c
    ${SQFS_NG_DIR}/lib/fstree/post_process.c

    # lib/common writer + helpers
    ${SQFS_NG_DIR}/lib/common/comp_opt.c
    ${SQFS_NG_DIR}/lib/common/compress.c
    ${SQFS_NG_DIR}/lib/common/data_writer.c
    ${SQFS_NG_DIR}/lib/common/hardlink.c
    ${SQFS_NG_DIR}/lib/common/parse_size.c
    ${SQFS_NG_DIR}/lib/common/perror.c
    ${SQFS_NG_DIR}/lib/common/print_size.c
    ${SQFS_NG_DIR}/lib/common/writer/cleanup.c
    ${SQFS_NG_DIR}/lib/common/writer/finish.c
    ${SQFS_NG_DIR}/lib/common/writer/init.c
    ${SQFS_NG_DIR}/lib/common/writer/serialize_fstree.c

    # lib/util (serial threadpool for 100% deterministic -j 1 output)
    ${SQFS_NG_DIR}/lib/util/alloc.c
    ${SQFS_NG_DIR}/lib/util/array.c
    ${SQFS_NG_DIR}/lib/util/canonicalize_name.c
    ${SQFS_NG_DIR}/lib/util/file_cmp.c
    ${SQFS_NG_DIR}/lib/util/filename_sane.c
    ${SQFS_NG_DIR}/lib/util/hash_table.c
    ${SQFS_NG_DIR}/lib/util/is_memory_zero.c
    ${SQFS_NG_DIR}/lib/util/mempool.c
    ${SQFS_NG_DIR}/lib/util/rbtree.c
    ${SQFS_NG_DIR}/lib/util/source_date_epoch.c
    ${SQFS_NG_DIR}/lib/util/str_table.c
    ${SQFS_NG_DIR}/lib/util/threadpool.c
    ${SQFS_NG_DIR}/lib/util/threadpool_serial.c
    ${SQFS_NG_DIR}/lib/util/xxhash.c

    # lib/io
    ${SQFS_NG_DIR}/lib/io/istream.c
    ${SQFS_NG_DIR}/lib/io/ostream.c
    ${SQFS_NG_DIR}/lib/io/unix/istream.c
    ${SQFS_NG_DIR}/lib/io/unix/ostream.c

    # Our core + JNI bridge
    sqfs_core.c
    sqfs_jni.c
)

add_library(a7iv_sqfs SHARED ${SQFS_SOURCES})

target_include_directories(a7iv_sqfs PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/sqfs_config
    ${CMAKE_CURRENT_SOURCE_DIR}
    ${SQFS_NG_DIR}/include
    ${SQFS_NG_DIR}/lib/sqfs
)

target_compile_definitions(a7iv_sqfs PRIVATE
    _GNU_SOURCE
    _FILE_OFFSET_BITS=64
)

target_compile_options(a7iv_sqfs PRIVATE
    -O2
    -Wno-unused-parameter
    -Wno-sign-compare
)

target_link_libraries(a7iv_sqfs
    z
    log
)
