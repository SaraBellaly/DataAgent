// Tests du client HTTP (src/api/client.ts) sans navigateur : node --test (npm test).
// fetch et window sont simulés ; on vérifie le traitement des réponses, y compris les erreurs du contrat /api/v1.
import assert from 'node:assert/strict'
import { afterEach, beforeEach, describe, it } from 'node:test'

import { api, ApiError, erreurV1, SESSION_EXPIRED_EVENT } from '../src/api/client.ts'

let events
let requests

function reponse(status, body, headers = {}) {
  return new Response(body === undefined ? null : JSON.stringify(body), {
    status, headers: { 'Content-Type': 'application/json', ...headers },
  })
}

function serveur(...reponses) {
  globalThis.fetch = async (url, init) => {
    requests.push({ url, init })
    const r = reponses.shift()
    if (r instanceof Error) throw r
    return r
  }
}

beforeEach(() => {
  events = []
  requests = []
  globalThis.window = { dispatchEvent: (e) => events.push(e.type) }
})
afterEach(() => {
  delete globalThis.fetch
  delete globalThis.window
})

describe('réponses réussies', () => {
  it('renvoie le JSON et envoie le cookie de session (même origine)', async () => {
    serveur(reponse(200, { id: 1 }))
    assert.deepEqual(await api('/api/v1/users/me'), { id: 1 })
    assert.equal(requests[0].init.credentials, 'same-origin')
  })

  it('envoie le corps JSON avec son en-tête', async () => {
    serveur(reponse(200, {}))
    await api('/api/v1/agent/questions', { method: 'POST', json: { question: 'Prix ?' } })
    assert.equal(requests[0].init.method, 'POST')
    assert.equal(requests[0].init.headers['Content-Type'], 'application/json')
    assert.equal(requests[0].init.body, '{"question":"Prix ?"}')
  })

  it('204 : aucun contenu', async () => {
    serveur(new Response(null, { status: 204 }))
    assert.equal(await api('/api/v1/auth/logout', { method: 'POST' }), undefined)
  })
})

describe('erreurs du contrat /api/v1', () => {
  it('interprète le code stable et le message', async () => {
    serveur(reponse(404, { erreur: { code: 'INTROUVABLE', message: 'Introuvable.', champs: [] } }))
    await assert.rejects(api('/api/v1/history/9'), (e) => {
      assert.ok(e instanceof ApiError)
      assert.equal(e.status, 404)
      assert.equal(e.code, 'INTROUVABLE')
      assert.equal(e.message, 'Introuvable.')
      return true
    })
  })

  it('422 : liste les champs fautifs', async () => {
    serveur(reponse(422, { erreur: { code: 'ENTREE_INVALIDE', message: 'Entrée invalide.', champs: ['email'] } }))
    await assert.rejects(api('/api/v1/auth/register', { method: 'POST', json: {}, authRoute: true }), (e) => {
      assert.equal(e.code, 'ENTREE_INVALIDE')
      assert.deepEqual(e.champs, ['email'])
      return true
    })
  })

  it('401 hors authentification : signale la session expirée', async () => {
    serveur(reponse(401, { erreur: { code: 'NON_AUTHENTIFIE', message: 'Session expirée.', champs: [] } }))
    await assert.rejects(api('/api/v1/history'), { code: 'NON_AUTHENTIFIE' })
    assert.deepEqual(events, [SESSION_EXPIRED_EVENT])
  })

  it('401 sur une route d’authentification : pas d’événement (identifiants faux)', async () => {
    serveur(reponse(401, { erreur: { code: 'NON_AUTHENTIFIE', message: 'Identifiants invalides.', champs: [] } }))
    await assert.rejects(api('/api/v1/auth/login', { method: 'POST', json: {}, authRoute: true }))
    assert.deepEqual(events, [])
  })

  it('503 : délai Retry-After transmis à l’interface', async () => {
    serveur(reponse(503, { erreur: { code: 'SERVICE_INDISPONIBLE', message: 'Saturé.', champs: [] } },
      { 'Retry-After': '12' }))
    await assert.rejects(api('/api/v1/agent/questions', { method: 'POST', json: {} }), (e) => {
      assert.equal(e.code, 'SERVICE_INDISPONIBLE')
      assert.equal(e.retryAfter, 12)
      return true
    })
  })
})

describe('autres cas', () => {
  it('API arrêtée : erreur réseau distincte d’une erreur HTTP', async () => {
    serveur(new TypeError('Failed to fetch'))
    await assert.rejects(api('/api/v1/users/me'), (e) => {
      assert.equal(e.status, 0)
      assert.equal(e.code, 'RESEAU')
      assert.match(e.message, /injoignable/)
      return true
    })
  })

  it('requête annulée : l’annulation est propagée telle quelle', async () => {
    const abort = new Error('annulé')
    abort.name = 'AbortError'
    serveur(abort)
    await assert.rejects(api('/api/v1/voice/transcribe'), { name: 'AbortError' })
  })

  it('ancien format {detail} toujours compris', async () => {
    serveur(reponse(409, { detail: 'Email déjà utilisé.' }))
    await assert.rejects(api('/api/auth/register'), { message: 'Email déjà utilisé.', code: 'INCONNU' })
  })

  it('500 sans corps : message générique', async () => {
    serveur(new Response('panne', { status: 500 }))
    await assert.rejects(api('/api/v1/dashboard'), { message: /serveur a rencontré une erreur/ })
  })

  it('erreurV1 rejette un corps mal formé', () => {
    assert.equal(erreurV1(null), null)
    assert.equal(erreurV1({ erreur: { code: 3 } }), null)
    assert.deepEqual(erreurV1({ erreur: { code: 'X', message: 'm', champs: ['a', 2] } }),
      { code: 'X', message: 'm', champs: ['a'] })
  })
})
