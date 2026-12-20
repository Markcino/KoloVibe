// The main read and write journeys of the mobile app against the Gateway API. Routes come from
// services/gateway/service/routes (catalog.py, engagement.py, points.py). Every request is tagged with its route
// shape (identifiers replaced by {id}) so results group like the kolovibe.access lines.
import http from 'k6/http';
import { check, group } from 'k6';
import { authHeaders, pick } from './config.js';

function tagged(name, params = {}) {
  return Object.assign({}, params, { tags: Object.assign({}, params.tags || {}, { name }) });
}

export function discoverVideos(baseUrl) {
  const response = http.get(`${baseUrl}/api/v1/videos?sort=recent`, tagged('/api/v1/videos'));
  if (response.status !== 200) {
    throw new Error(`setup could not list videos (HTTP ${response.status})`);
  }
  const ids = (response.json('items') || []).map((item) => item.id);
  if (ids.length === 0) {
    throw new Error('the target has no published videos; seed the disposable environment first');
  }
  return ids;
}

export function browseFeed(baseUrl, videoIds) {
  group('browse feed', () => {
    const recent = http.get(`${baseUrl}/api/v1/videos?sort=recent`, tagged('/api/v1/videos'));
    check(recent, { 'feed 200': (r) => r.status === 200 });
    const cursor = recent.status === 200 ? recent.json('next_cursor') : null;
    if (cursor) {
      const next = http.get(`${baseUrl}/api/v1/videos?sort=recent&cursor=${encodeURIComponent(cursor)}`,
        tagged('/api/v1/videos'));
      check(next, { 'feed page 200': (r) => r.status === 200 });
    }
    const trending = http.get(`${baseUrl}/api/v1/videos?sort=trending`, tagged('/api/v1/videos'));
    check(trending, { 'trending 200': (r) => r.status === 200 });
  });
  group('watch detail', () => {
    const id = pick(videoIds);
    const detail = http.get(`${baseUrl}/api/v1/videos/${id}`, tagged('/api/v1/videos/{id}'));
    check(detail, { 'video 200': (r) => r.status === 200 });
  });
}

// Comments are read only by a signed-in account (the Gateway answers 401 otherwise), so this journey needs a
// test-account token; the anonymous browse above never requests them (local control test D-13).
export function readComments(baseUrl, videoIds, token) {
  group('read comments', () => {
    const id = pick(videoIds);
    const comments = http.get(`${baseUrl}/api/v1/videos/${id}/comments`,
      tagged('/api/v1/videos/{id}/comments', authHeaders(token)));
    check(comments, { 'comments 200': (r) => r.status === 200 });
  });
}

export function searchCreators(baseUrl) {
  group('search creators', () => {
    const term = pick(['a', 'ko', 'music', 'dance', 'news']);
    const response = http.get(`${baseUrl}/api/v1/creators/search?q=${term}`, tagged('/api/v1/creators/search'));
    check(response, { 'search 200': (r) => r.status === 200 });
  });
}

export function engage(baseUrl, videoIds, token) {
  const params = authHeaders(token);
  const id = pick(videoIds);
  group('engage', () => {
    const watch = http.post(`${baseUrl}/api/v1/videos/${id}/watch-sessions`, null,
      tagged('/api/v1/videos/{id}/watch-sessions', params));
    check(watch, { 'watch session accepted': (r) => r.status === 200 || r.status === 201 });

    const like = http.put(`${baseUrl}/api/v1/videos/${id}/like`, null, tagged('/api/v1/videos/{id}/like', params));
    check(like, { 'like 200': (r) => r.status === 200 });
    const unlike = http.del(`${baseUrl}/api/v1/videos/${id}/like`, null, tagged('/api/v1/videos/{id}/like', params));
    check(unlike, { 'unlike 200': (r) => r.status === 200 });

    const comment = http.post(`${baseUrl}/api/v1/videos/${id}/comments`,
      JSON.stringify({ text: `k6 load test ${__VU}-${__ITER}` }),
      tagged('/api/v1/videos/{id}/comments', params));
    check(comment, { 'comment accepted': (r) => r.status === 200 || r.status === 201 });
  });
}
