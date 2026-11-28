import { describe, expect, it } from 'vitest'
import { webVideoStreamUrl } from './video'

describe('webVideoStreamUrl', () => {
  it('mjpeg 는 크기·품질 인자를 붙인다 (서버 중계 8.4 와 같은 크기)', () => {
    expect(webVideoStreamUrl('http://pi:8080/', '/head_camera/image_raw', 'mjpeg', '&width=640&height=480&quality=70')).toBe(
      'http://pi:8080/stream?topic=/head_camera/image_raw&type=mjpeg&width=640&height=480&quality=70',
    )
  })
  it('ros_compressed 는 카메라 노드의 JPEG 를 그대로 받아 크기·품질 인자를 붙이지 않는다', () => {
    expect(webVideoStreamUrl('http://pi:8080', '/wrist/color/image_raw', 'ros_compressed', '&quality=70')).toBe(
      'http://pi:8080/stream?topic=/wrist/color/image_raw&type=ros_compressed',
    )
  })
})
