# 第三方组件许可

本仓库中项目贡献者编写的代码以根目录的 MIT 许可证授权。第三方组件及其修改版本仍受各自许可证约束；本说明不改变第三方许可证的条款。

- **Asterisk 22.12.0**：GPL 第 2 版及其许可证文件中列出的例外。构建时从 [Asterisk 官方源码发布目录](https://downloads.asterisk.org/pub/telephony/asterisk/releases/asterisk-22.12.0.tar.gz)获取源码，使用 `deploy/asterisk/patch_sms_receipts.py` 修改。许可证见 [Asterisk LICENSE](https://github.com/asterisk/asterisk/blob/22.12.0/LICENSE)。
- **asterisk-chan-quectel**：GPL 第 2 版。构建时使用 [固定版本的源码](https://github.com/biaide/asterisk-chan-quectel/tree/005f74f11a8bac5102e17a6d092136f20336f4db)，并使用 `deploy/asterisk/patch_quectel.py` 修改。许可证见[驱动 LICENSE](https://github.com/biaide/asterisk-chan-quectel/blob/005f74f11a8bac5102e17a6d092136f20336f4db/LICENSE.txt)。
- 其他 Go、Node.js 和系统依赖各自的许可条款适用于相应组件；依赖版本由 `go.mod`、`go.sum`、`web/package-lock.json` 和构建文件记录。

构建和分发组合软件时，请检查各组件及其修改版本适用的源码提供、版权声明和许可证随附要求。
