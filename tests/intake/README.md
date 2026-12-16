# 收件助手界面验收

在源码根目录准备好服务端依赖、构建好的 web/dist、Node.js 22 和 Playwright 的 Chromium 后运行以下命令。浏览器安装在本机时，可用 CHROME_PATH 指向可执行文件。

~~~sh
python tests/intake/run.py
~~~

每次会创建临时库和随机回环端口，校验临时库身份后才允许写入。自动测试会忽略当前进程继承的 NEXUS 配置，不会使用真实飞书、邮箱或模型。可加 --screenshots 保留合成样例截图。

检查项包括票号金额核对、两版差额、绑定原件、归档后查看来源、照片归属、暂存与恢复、重复文件复用、手工上传以及 375 至 1440 像素视口。模型与飞书另由服务端、连接器测试覆盖。

若尚未安装 Playwright，可在源码根目录安装到 tests 目录，供三个浏览器用例共用。

~~~sh
npm install --prefix tests --no-save --package-lock=false playwright@1.62.1
tests/node_modules/.bin/playwright install chromium
.venv/bin/python -B tests/intake/run.py
~~~
