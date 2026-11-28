// Copyright 2026 Jonathan Darko Adoo
// SPDX-License-Identifier: BSD-3-Clause
// A201 changes: A201 calibration file, read_only writes nothing,
// velocity-commanded continuous joint (wheel mode), goal speed limit.

#ifndef SO101_HARDWARE__SO101_SYSTEM_HPP_
#define SO101_HARDWARE__SO101_SYSTEM_HPP_

#include <atomic>
#include <cstdint>
#include <memory>
#include <string>
#include <vector>

#include "hardware_interface/system_interface.hpp"
#include "hardware_interface/types/hardware_interface_return_values.hpp"
#include "rclcpp/rclcpp.hpp"
#include "rclcpp_lifecycle/state.hpp"
#include "so101_hardware/calibration.hpp"
#include "so101_hardware/feetech_bus.hpp"
#include "so101_hardware/serial_port.hpp"

namespace so101_hardware
{

// ros2_control system for the SO-101 follower arm: six Feetech STS3215
// servos on one serial bus, calibrated with LeRobot.
//
// Hardware parameters (<hardware><param>):
//   port              serial device, e.g. /dev/ttyACM0 (required)
//   calibration_file  LeRobot calibration JSON (required)
//   baud_rate         default 1000000
//   reply_timeout_ms  per-servo reply timeout, default 10
//   max_consecutive_read_errors  default 5; read() returns ERROR after that
//   configure_servos  apply LeRobot's servo settings on configure, default true
//   disable_torque_on_deactivate  default true (the arm then goes limp)
//   read_only         never enable torque; feedback only, the arm stays limp.
//                     For checking directions and calibration by hand.
//                     A201: nothing at all is written to the bus.
//   p_coefficient, i_coefficient, d_coefficient  default 16, 0, 32 (LeRobot)
//
// A201 hardware parameters:
//   calibration_format  "lerobot" (default) or "a201": calibration_file is then
//                     robot/config/arm_calibration.yaml. The servo EEPROM is
//                     only read (configure_servos must be false).
//   goal_velocity     Goal_Velocity [ticks/s] written to position joints on
//                     activate: the servo's own speed limit. Default -1 (keep)
//   acceleration      Acceleration written to position joints on activate.
//                     Default -1 (keep)
//   range_margin      ticks kept inside raw_min/raw_max (a201), default 0
//   max_goal_speed    [rad/s] the goal of a position joint moves at most this
//                     fast, whatever the command does. Default 0 (off)
//
// Joint parameters (<joint><param>):
//   motor             key in the calibration file, default: the joint name
//   mapping           "centered" (default) or "linear"; linear maps the
//                     calibrated range onto the command interface min/max
//                     (A201: ignored for calibration_format a201)
//   max_torque_limit, protection_current, overload_torque  optional servo
//                     protection settings (LeRobot sets them on the gripper)
//   p_coefficient     optional per-joint override of the hardware P gain
//   max_velocity      A201: [rad/s] required for a velocity-commanded joint
//
// Interfaces: command "position"; state "position" (required) and optionally
// "velocity", "load" (fraction of max torque, -1..1), "temperature" (deg C),
// "voltage" (V).
// A201: a continuous joint (no raw_min/raw_max in the a201 file) has command
// "velocity" instead and must be in wheel mode (Operating_Mode 1). Its
// position state counts whole turns instead of jumping every revolution.
class SO101SystemHardware : public hardware_interface::SystemInterface
{
public:
  RCLCPP_SHARED_PTR_DEFINITIONS(SO101SystemHardware)

  hardware_interface::CallbackReturn on_init(
    const hardware_interface::HardwareComponentInterfaceParams & params) override;
  hardware_interface::CallbackReturn on_configure(
    const rclcpp_lifecycle::State & previous_state) override;
  hardware_interface::CallbackReturn on_cleanup(
    const rclcpp_lifecycle::State & previous_state) override;
  hardware_interface::CallbackReturn on_activate(
    const rclcpp_lifecycle::State & previous_state) override;
  hardware_interface::CallbackReturn on_deactivate(
    const rclcpp_lifecycle::State & previous_state) override;
  hardware_interface::CallbackReturn on_shutdown(
    const rclcpp_lifecycle::State & previous_state) override;
  hardware_interface::CallbackReturn on_error(
    const rclcpp_lifecycle::State & previous_state) override;

  hardware_interface::return_type read(
    const rclcpp::Time & time, const rclcpp::Duration & period) override;
  hardware_interface::return_type write(
    const rclcpp::Time & time, const rclcpp::Duration & period) override;

  // A201: a velocity command no controller claims is treated as 0.
  hardware_interface::return_type perform_command_mode_switch(
    const std::vector<std::string> & start_interfaces,
    const std::vector<std::string> & stop_interfaces) override;

private:
  struct Joint
  {
    std::string name;
    std::string motor;
    uint8_t id = 0;
    MotorCalibration calibration;
    std::unique_ptr<JointMapping> mapping;
    bool has_velocity = false;
    bool has_load = false;
    bool has_temperature = false;
    bool has_voltage = false;
    int max_torque_limit = -1;
    int protection_current = -1;
    int overload_torque = -1;
    int p_coefficient = -1;
    int last_ticks = 0;
    // Commands are clamped to [lower, upper]: the URDF limits (less a small
    // margin) intersected with the calibrated range, so the plugin enforces
    // the limits itself.
    double lower = 0.0;
    double upper = 0.0;
    // Set when the joint starts outside [lower, upper]: its goal then moves
    // in at kEaseInSpeed instead of jumping, until it reaches the command.
    bool easing_in = false;
    double goal = 0.0;
    // A201: velocity-commanded continuous joint (wheel mode)
    bool velocity_command = false;
    double max_velocity = 0.0;  // rad/s
    std::unique_ptr<std::atomic<bool>> velocity_claimed;
    // A201: multi-turn position of a continuous joint, in ticks
    int64_t turn_ticks = 0;
    bool has_turn_ticks = false;
  };

  bool open_bus();
  void close_bus();
  bool verify_servos();
  bool verify_a201_servos();
  bool apply_servo_settings();
  bool write_if_different(
    const Joint & joint, feetech::Register reg, uint32_t value,
    bool * torque_disabled);
  bool set_torque(bool enable);
  bool read_feedback();
  // A201: Goal_Velocity 0 on every velocity joint (best effort)
  bool stop_velocity_joints();

  std::vector<Joint> joints_;
  std::vector<uint8_t> ids_;
  std::vector<uint8_t> position_ids_;  // A201
  std::vector<uint8_t> velocity_ids_;  // A201

  std::string port_;
  std::string calibration_file_;
  int baud_rate_ = 1000000;
  int reply_timeout_ms_ = 10;
  int max_consecutive_read_errors_ = 5;
  bool configure_servos_ = true;
  bool disable_torque_on_deactivate_ = true;
  bool read_only_ = false;
  int p_coefficient_ = 16;
  int i_coefficient_ = 0;
  int d_coefficient_ = 32;
  // A201
  bool a201_calibration_ = false;
  int goal_velocity_ = -1;
  int acceleration_ = -1;
  int range_margin_ = 0;
  double max_goal_speed_ = 0.0;

  SerialPort serial_;
  std::unique_ptr<FeetechBus> bus_;
  int consecutive_read_errors_ = 0;
  bool torque_enabled_ = false;
};

}  // namespace so101_hardware

#endif  // SO101_HARDWARE__SO101_SYSTEM_HPP_
