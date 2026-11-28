import { describe, expect, it } from 'vitest'
import { shouldFallBackToSingle, videoErrorText, visibleCameras } from './camera'

describe('visibleCameras', () => {
  it('둘 다 보기는 머리·손목, 하나씩 보기는 고른 카메라만', () => {
    expect(visibleCameras('both', 'wrist')).toEqual(['front', 'wrist'])
    expect(visibleCameras('single', 'wrist')).toEqual(['wrist'])
    expect(visibleCameras('single', 'front')).toEqual(['front'])
  })
})

describe('shouldFallBackToSingle', () => {
  it('둘 다 보기에서 동시 영상 수를 넘으면(VIDEO_BUSY) 하나씩으로', () => {
    expect(shouldFallBackToSingle('both', 'VIDEO_BUSY')).toBe(true)
  })

  it('다른 오류나 이미 하나씩 보기면 바꾸지 않는다', () => {
    expect(shouldFallBackToSingle('both', 'VIDEO_UNREACHABLE')).toBe(false)
    expect(shouldFallBackToSingle('both', undefined)).toBe(false)
    expect(shouldFallBackToSingle('single', 'VIDEO_BUSY')).toBe(false)
  })
})

describe('videoErrorText', () => {
  it('8.4 오류 코드를 운영자 문장으로', () => {
    expect(videoErrorText({ code: 'VIDEO_BUSY', detail: '' })).toContain('4개')
    expect(videoErrorText({ code: 'VIDEO_NOT_CONFIGURED', detail: '' })).toContain('ROBOT_VIDEO_URL')
    expect(videoErrorText({ code: 'VIDEO_UNREACHABLE', detail: '' })).toContain('web_video_server')
  })

  it('모르는 코드는 서버 detail, 이유를 모르면 기본 문장', () => {
    expect(videoErrorText({ code: 'X', detail: '서버 설명' })).toBe('서버 설명')
    expect(videoErrorText(undefined)).toBe('영상을 받지 못했습니다')
  })
})
