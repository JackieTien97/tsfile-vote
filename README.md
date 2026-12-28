# Apache TsFile 发版投票检查工具

一键验证 Apache TsFile Release Candidate (RC) 包，自动完成签名校验、源码检查、编译构建，并生成投票邮件。

## 功能概览

脚本按顺序执行以下 6 个阶段：

| 阶段 | 内容 |
|------|------|
| **Phase 0** | 检查前置依赖（Java、Maven、GPG、SVN、unzip、shasum） |
| **Phase 1** | 从 ASF dist 仓库下载 RC 产物，校验文件完整性 |
| **Phase 2** | 自动同步 KEYS 并导入新公钥，验证 GPG 签名和 SHA512 校验和 |
| **Phase 3** | 检查 LICENSE / NOTICE、SNAPSHOT 依赖、版本号一致性、二进制文件、RAT 许可证头 |
| **Phase 4** | `mvn clean install -DskipTests -P with-java[,with-cpp,with-python] -Dscan=false` 编译源码 |
| **Phase 5** | 根据检查结果生成 `+1` 或 `-1` 投票邮件 |

## 前置依赖

- Python 3.10+（仅使用标准库，无需 pip install）
- JDK 17+
- Maven 3.6+
- GnuPG (`gpg`)
- Subversion (`svn`)
- `unzip`
- `shasum`

## 使用方式

```bash
python check_tsfile_release.py <version> <rc> [--with-cpp] [--with-python]
```

**示例：**

```bash
# 仅构建 Java（默认）
python check_tsfile_release.py 2.3.0 rc1

# 同时构建 C++
python check_tsfile_release.py 2.3.0 rc1 --with-cpp

# 同时构建 Python
python check_tsfile_release.py 2.3.0 rc1 --with-python

# 构建全部
python check_tsfile_release.py 2.3.0 rc1 --with-cpp --with-python
```

> `--with-cpp` 和 `--with-python` 需要额外安装 `cmake` 和 `g++`。

脚本会在当前目录下创建 `tsfile-release-check-2.3.0-rc1/` 工作目录，所有下载和构建产物都在其中。

## GPG KEYS 自动管理

每次发版可能由不同的 Release Manager 签名，脚本会**自动处理公钥同步**：

1. 从 `https://dist.apache.org/repos/dist/dev/tsfile/KEYS` 下载最新 KEYS 文件
2. 通过 `gpg --dry-run --import` 提取远程 KEYS 中所有公钥 ID（不实际导入）
3. 与本地 GPG keyring 中已有的 key ID 进行对比
4. 如果发现新的公钥，自动导入并打印导入结果
5. 如果所有公钥已存在，跳过导入

无需手动执行 `gpg --import`，也不用担心遗漏新签名者的公钥。

## 输出说明

### 控制台输出

每个检查项会显示 ✅（通过）或 ❌（失败），最终汇总通过/失败数量。

### 投票邮件

检查完成后，脚本会在工作目录下生成 `vote-email.txt`，内容示例：

**全部通过时：**

```
+1 (binding)

I checked the following items:

- [x] Download links are valid
- [x] All expected release artifacts are present (source release + .asc + .sha512)
- [x] Checksums and PGP signatures are valid
- [x] LICENSE and NOTICE files are correct
- [x] No SNAPSHOT dependencies found
- [x] No unexpected binary files in source
- [x] All source files have ASF license headers (RAT check passed)
- [x] Version number in pom.xml is consistent (2.3.0)
- [x] Source code compiles successfully

Build:
- Source compilation: SUCCESS (120s)

Test environment:
- OS: macOS-15.4-arm64
- JDK: openjdk version "17.0.10" 2024-01-16
- Maven: Apache Maven 3.9.6
```

**有失败项时：** 生成 `-1 (binding)` 邮件，列出所有失败和通过的检查项。

将邮件内容复制发送到 `dev@tsfile.apache.org` 即可。

## 目录结构

```
tsfile-vote/
├── check_tsfile_release.py          # 检查脚本
├── test_check_tsfile_release.py     # 单元测试（python3 -m unittest -v）
├── README.md                        # 中文文档
├── README_EN.md                     # 英文文档
└── tsfile-release-check-2.3.0-rc1/  # 工作目录（运行后生成）
    ├── apache-tsfile-2.3.0-source-release.zip
    ├── apache-tsfile-2.3.0-source-release.zip.asc
    ├── apache-tsfile-2.3.0-source-release.zip.sha512
    ├── apache-tsfile-2.3.0/          # 解压后的源码
    ├── build.log                     # 构建日志
    └── vote-email.txt                # 生成的投票邮件
```

## 许可证

本项目采用 [Apache License 2.0](LICENSE) 许可证。
