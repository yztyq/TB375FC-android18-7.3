/* SPDX-License-Identifier: GPL-2.0 */
/* k73: 44 条 lens 槽位名 -> 实际定义符号的真函数转发（不用 asm .set，.set 对未定义符号不产生重定位） */
#include <linux/i2c.h>
#include <linux/fs.h>
#include <linux/spinlock.h>

extern int BU24253AF_SetI2Cclient(struct i2c_client *pstAF_I2Cclient, spinlock_t *pAF_SpinLock, int *pAF_Opened);
int BU24253AF_SetI2Cclient_Main3(struct i2c_client *pstAF_I2Cclient, spinlock_t *pAF_SpinLock, int *pAF_Opened)
{
	return BU24253AF_SetI2Cclient(pstAF_I2Cclient, pAF_SpinLock, pAF_Opened);
}

extern long BU24253AF_Ioctl(struct file *a_pstFile, unsigned int a_u4Command, unsigned long a_u4Param);
long BU24253AF_Ioctl_Main3(struct file *a_pstFile, unsigned int a_u4Command, unsigned long a_u4Param)
{
	return BU24253AF_Ioctl(a_pstFile, a_u4Command, a_u4Param);
}

extern int BU24253AF_Release(struct inode *a_pstInode, struct file *a_pstFile);
int BU24253AF_Release_Main3(struct inode *a_pstInode, struct file *a_pstFile)
{
	return BU24253AF_Release(a_pstInode, a_pstFile);
}

extern int BU24253AF_GetFileName(unsigned char *pFileName);
int BU24253AF_GetFileName_Main3(unsigned char *pFileName)
{
	return BU24253AF_GetFileName(pFileName);
}

extern int GT9772AF_SetI2Cclient(struct i2c_client *pstAF_I2Cclient, spinlock_t *pAF_SpinLock, int *pAF_Opened);
int GT9772AF_SetI2Cclient_Main3(struct i2c_client *pstAF_I2Cclient, spinlock_t *pAF_SpinLock, int *pAF_Opened)
{
	return GT9772AF_SetI2Cclient(pstAF_I2Cclient, pAF_SpinLock, pAF_Opened);
}

extern long GT9772AF_Ioctl(struct file *a_pstFile, unsigned int a_u4Command, unsigned long a_u4Param);
long GT9772AF_Ioctl_Main3(struct file *a_pstFile, unsigned int a_u4Command, unsigned long a_u4Param)
{
	return GT9772AF_Ioctl(a_pstFile, a_u4Command, a_u4Param);
}

extern int GT9772AF_Release(struct inode *a_pstInode, struct file *a_pstFile);
int GT9772AF_Release_Main3(struct inode *a_pstInode, struct file *a_pstFile)
{
	return GT9772AF_Release(a_pstInode, a_pstFile);
}

extern int GT9772AF_GetFileName(unsigned char *pFileName);
int GT9772AF_GetFileName_Main3(unsigned char *pFileName)
{
	return GT9772AF_GetFileName(pFileName);
}
