// Copyright 2026 Jonathan Darko Adoo
// SPDX-License-Identifier: BSD-3-Clause
// A201 changes: A201 calibration file and zeroed/continuous mapping.

#ifndef SO101_HARDWARE__CALIBRATION_HPP_
#define SO101_HARDWARE__CALIBRATION_HPP_

#include <map>
#include <string>

namespace so101_hardware
{

// One motor's entry in a LeRobot calibration file, e.g.
// ~/.cache/huggingface/lerobot/calibration/robots/so_follower/my_follower.json
// LeRobot writes homing_offset and the range into the servo's EEPROM, so
// Present_Position is already offset-corrected and lies in [range_min, range_max].
//
// A201: the same struct also holds an entry of robot/config/arm_calibration.yaml.
// That calibration stays in the file and the servo EEPROM is left as it is, so
// raw_zero is the Present_Position at joint zero and homing_offset is the
// EEPROM value read when raw_zero was measured (checked, never written).
struct MotorCalibration
{
  int id = 0;
  int drive_mode = 0;  // 1 = reversed direction
  int homing_offset = 0;
  int range_min = 0;
  int range_max = 0;
  // A201 only
  int raw_zero = -1;  // -1: LeRobot calibration (zero at mid-range)
  bool has_homing_offset = true;
  bool continuous = false;  // no range: the joint turns all the way round
};

// Throws std::runtime_error with a readable message on a missing file or bad
// content.
std::map<std::string, MotorCalibration> load_lerobot_calibration(const std::string & path);

// A201: robot/config/arm_calibration.yaml (top-level "joints:" map with id,
// raw_zero, sign and, unless the joint is continuous, raw_min and raw_max).
// Throws std::runtime_error like load_lerobot_calibration.
std::map<std::string, MotorCalibration> load_a201_calibration(const std::string & path);

// A201: fold a tick difference into [-2048, 2048).
int wrap_ticks(int delta);

// Converts between servo ticks and the joint position used in the URDF.
class JointMapping
{
public:
  // Revolute joint, zero at the middle of the calibrated range (LeRobot's
  // "degrees" mode, matching the SO-101 "new calibration" URDF).
  static JointMapping centered(const MotorCalibration & calibration);
  // Linear map of [range_min, range_max] onto [position_at_min,
  // position_at_max]; used for the gripper, which LeRobot treats as 0-100 %.
  static JointMapping linear(
    const MotorCalibration & calibration,
    double position_at_min, double position_at_max);
  // A201: rad = sign * wrap(ticks - raw_zero) * 2*pi / 4096, the formula of
  // arm_calibration.yaml. A continuous joint is not wrapped: it is given
  // multi-turn ticks (see SO101SystemHardware::read_feedback).
  static JointMapping zeroed(const MotorCalibration & calibration);

  double ticks_to_position(double ticks) const;
  // Clamped to the calibrated range, so the servo is never asked to leave it.
  int position_to_ticks(double position) const;
  // ticks/s -> position units/s
  double ticks_to_velocity(double ticks_per_second) const;
  // A201: position units/s -> ticks/s (for Goal_Velocity in wheel mode)
  double velocity_to_ticks(double velocity) const;

  int range_min() const {return range_min_;}
  int range_max() const {return range_max_;}

private:
  JointMapping(
    int range_min, int range_max, double ticks_at_zero, double units_per_tick,
    bool wrap = false);

  int range_min_;
  int range_max_;
  double ticks_at_zero_;
  double units_per_tick_;  // signed; includes drive_mode
  bool wrap_;  // A201: fold ticks - ticks_at_zero into [-2048, 2048)
};

}  // namespace so101_hardware

#endif  // SO101_HARDWARE__CALIBRATION_HPP_
