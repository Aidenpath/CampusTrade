// utils.js — 前端统一请求工具（三组合并版）
// 同源部署，BASE_URL 留空即可；若跨域调试可填 http://IP:8000

const BASE_URL = '';

// ── Token 管理 ────────────────────────────────────────────────────────────────
function getToken()  { return window._authToken || localStorage.getItem('token') || ''; }
function setToken(token, userId, username, avatarUrl) {
  window._authToken = token;
  localStorage.setItem('token',      token);
  localStorage.setItem('user_id',    String(userId));
  localStorage.setItem('username',   username);
  localStorage.setItem('avatar_url', avatarUrl || '/static/default_avatar.png');
}
function clearToken() {
  window._authToken = '';
  ['token', 'user_id', 'username', 'avatar_url'].forEach(k => localStorage.removeItem(k));
}
function currentUserId()   { return parseInt(localStorage.getItem('user_id') || '0', 10); }
function currentUsername() { return localStorage.getItem('username') || ''; }
function currentAvatar()   { return localStorage.getItem('avatar_url') || '/static/default_avatar.png'; }
function isLoggedIn()      { return !!getToken(); }

// ── 请求封装 ──────────────────────────────────────────────────────────────────
async function apiGet(path) {
  const res = await fetch(BASE_URL + path, {
    headers: { 'Authorization': 'Bearer ' + getToken() },
  });
  return _handleRes(res);
}

async function apiJson(path, method, obj) {
  const res = await fetch(BASE_URL + path, {
    method,
    headers: {
      'Authorization': 'Bearer ' + getToken(),
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(obj),
  });
  return _handleRes(res);
}

async function apiSend(path, method, formData) {
  const res = await fetch(BASE_URL + path, {
    method,
    headers: { 'Authorization': 'Bearer ' + getToken() },
    body: formData,
  });
  return _handleRes(res);
}

async function apiUpload(path, formData) {
  const res = await fetch(BASE_URL + path, {
    method: 'POST',
    headers: { 'Authorization': 'Bearer ' + getToken() },
    body: formData,
  });
  return _handleRes(res);
}

async function _handleRes(res) {
  let data = {};
  try { data = await res.json(); } catch (e) {}
  if (!res.ok) {
    if (res.status === 401) {
      clearToken();
      location.href = '/pages/login.html';
    }
    throw new Error((data && data.detail) ? data.detail : '请求失败 (' + res.status + ')');
  }
  return data;
}

// ── 提示 ──────────────────────────────────────────────────────────────────────
function toast(msg, type = 'info') {
  let box = document.getElementById('_toast');
  if (!box) {
    box = document.createElement('div');
    box.id = '_toast';
    Object.assign(box.style, {
      position: 'fixed', bottom: '24px', left: '50%', transform: 'translateX(-50%)',
      padding: '10px 22px', borderRadius: '8px', fontSize: '14px', fontWeight: '600',
      zIndex: '9999', opacity: '0', transition: 'opacity .3s',
      background: '#333', color: '#fff', pointerEvents: 'none',
    });
    document.body.appendChild(box);
  }
  const colors = { success: '#27ae60', error: '#e5484d', info: '#2f6fed' };
  box.style.background = colors[type] || colors.info;
  box.textContent = msg;
  box.style.opacity = '1';
  clearTimeout(box._t);
  box._t = setTimeout(() => { box.style.opacity = '0'; }, 2200);
}

// ── 登录守卫 ──────────────────────────────────────────────────────────────────
function requireLogin() {
  if (!getToken()) {
    toast('请先登录', 'error');
    setTimeout(() => { location.href = '/pages/login.html'; }, 800);
    return false;
  }
  return true;
}

// ── 顶部导航（兼容 1-1 组页面）──────────────────────────────────────────────
function renderNav(active) {
  const uname = currentUsername();
  const avatar = currentAvatar();
  const right = uname
    ? `<a href="/pages/profile.html" style="display:flex;align-items:center;gap:6px">
         <img src="${esc(avatar)}" style="width:28px;height:28px;border-radius:50%;object-fit:cover;border:1.5px solid #ddd">
         <span class="nav-user">${esc(uname)}</span>
       </a>
       <a href="javascript:void(0)" onclick="logout()">退出</a>`
    : `<a href="/pages/login.html">登录</a>
       <a href="/pages/register.html" class="btn sm">注册</a>`;
  const nav = `
    <div class="nav">
      <div class="nav-inner">
        <a href="/pages/home.html" class="logo">🛒 校园二手</a>
        <div class="nav-links">
          <a href="/pages/home.html"    class="${active === 'home'    ? 'on' : ''}">商城首页</a>
          <a href="/pages/publish.html" class="${active === 'publish' ? 'on' : ''}">发布商品</a>
          <a href="/pages/mine.html"    class="${active === 'mine'    ? 'on' : ''}">我的发布</a>
          <a href="/pages/orders.html"  class="${active === 'orders'  ? 'on' : ''}">我的订单</a>
          <a href="/pages/profile.html" class="${active === 'profile' ? 'on' : ''}">个人中心</a>
          ${right}
        </div>
      </div>
    </div>`;
  document.body.insertAdjacentHTML('afterbegin', nav);
}

function logout() {
  clearToken();
  toast('已退出登录');
  setTimeout(() => { location.href = '/pages/login.html'; }, 600);
}

// XSS 防护
function esc(s) {
  if (s == null) return '';
  return String(s).replace(/[&<>"']/g, c => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
  ));
}
