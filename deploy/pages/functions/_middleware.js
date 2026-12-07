// Cloudflare Pages 中间件：按访问域名决定根路径返回哪个版本
//   dev.dungeonraid.win/   → 开发版 dungeon-raid-dev.html
//   其它(dungeonraid.win/)  → 正式版 dungeon-raid.html
// 中国大陆的游戏入口跳转到腾讯云镜像，保留录像等查询参数。
export async function onRequest(context) {
  const { request, next, env } = context;
  const url = new URL(request.url);
  const isDevHost = url.hostname === 'dev.dungeonraid.win';
  const isGameHost = url.hostname === 'dungeonraid.win' || isDevHost;
  const isGameEntry = ['/', '/index.html', '/dungeon-raid.html', '/dungeon-raid-dev.html'].includes(url.pathname);
  if (request.method === 'GET' && isGameHost && isGameEntry && request.cf?.country === 'CN') {
    url.hostname = 'dungeonraid.cn';
    if (url.pathname === '/') {
      url.pathname = isDevHost ? '/dungeon-raid-dev.html' : '/dungeon-raid.html';
    }
    return new Response(null, {
      status: 302,
      headers: { Location: url.href, 'Cache-Control': 'no-store' },
    });
  }
  if (url.pathname === '/') {
    const file = url.hostname.startsWith('dev.') ? '/dungeon-raid-dev.html' : '/dungeon-raid.html';
    return env.ASSETS.fetch(new URL(file, url));
  }
  return next();
}
