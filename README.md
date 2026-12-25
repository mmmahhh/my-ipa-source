# 我的开源软件源

自动追踪这几个 GitHub 开源项目的最新 Release，生成一个 IPA 软件源 `apps.json`，
可以添加到 **全能签、万能签、Feather、AltStore**：

- Nodyssey（`5151561/nodyssey`）
- LiveContainer（`LiveContainer/LiveContainer`）
- AniCh（`Sle2p/AniCh`）
- iReloc（`copymuse/iReloc`）

GitHub Actions 每天北京时间 10:00 自动检查一次，有新版本就更新 `apps.json`。

## 使用步骤

1. 登录 GitHub，右上角 **+** → **New repository**，新建一个**公开（Public）**仓库，
   名字随意，比如 `my-ipa-repo`。公开仓库的 raw 链接才能被签名工具直接访问。
2. 把本文件夹里的所有文件上传到仓库（注意包含隐藏的 `.github` 文件夹和 `icons` 文件夹）：
   - 网页上传：仓库页面 **Add file** → **Upload files**，把文件拖进去后提交。
     如果网页上传丢了 `.github` 文件夹，可以在仓库里 **Add file** → **Create new file**，
     文件名填 `.github/workflows/update-repo.yml`，把内容粘贴进去。
   - 或者用命令行：
     ```bash
     git init
     git add .
     git commit -m "init"
     git branch -M main
     git remote add origin https://github.com/<用户名>/<仓库名>.git
     git push -u origin main
     ```
3. 打开仓库的 **Settings** → **Actions** → **General**，在 **Workflow permissions** 里
   选择 **Read and write permissions** 并保存（否则自动提交会失败）。
4. 打开 **Actions** 页面，左边选 **更新软件源 apps.json**，点 **Run workflow** 手动运行一次。
   运行成功后仓库里会出现（或更新）`apps.json`。
5. 在全能签里 **添加软件源**，填入：
   ```
   https://raw.githubusercontent.com/<用户名>/<仓库名>/main/apps.json
   ```
   把 `<用户名>` 和 `<仓库名>` 换成你自己的。

## 添加更多软件

编辑 `generate_repo.py` 顶部的 `APPS` 列表，照着已有的格式加一段，最少只需要写仓库：

```python
{
    "repo": "作者/仓库名",
},
```

如果一个 Release 里有多个 `.ipa`，用 `"assetRegex"` 指定要哪一个；
如果想包含测试版（Pre-release），加 `"includePrereleases": True`。

## 说明

- **Nodyssey**：默认只取正式版。目前最新正式版是 v1.2.23.1，更新的 v1.2.24-dev.1 是测试版。
- **LiveContainer**：官方说明稳定版 3.8.0 已过时、推荐 nightly，所以这里追踪 nightly，
  版本号从 ipa 内部读取（当前为 3.8.16）。默认选独立版 `LiveContainer.ipa`；
  想要内置 SideStore 的版本，可以打开脚本里注释掉的那段配置。
- 如果某个仓库临时抓取失败，会保留上一次生成的数据，不会让软件从源里消失。
